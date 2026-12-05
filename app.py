"""FastAPI local web dashboard & telemetry server for the Music_HiRes pipeline."""

import argparse
import asyncio
import csv
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from pathlib import Path
from typing import Optional

import requests
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from music_utils import (
    AUDIO_EXTENSIONS,
    CSV_FIELDNAMES,
    find_existing_lossless,
    load_dotenv,
    load_not_found_rows,
    normalize,
    save_not_found_rows,
)
from slskd_downloader import make_session, search_and_queue

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / 'extracted_songs.csv'
DASHBOARD_HTML = BASE_DIR / 'dashboard.html'
FRONTEND_DIST = BASE_DIR / 'frontend' / 'dist'
FRONTEND_INDEX = FRONTEND_DIST / 'index.html'
WALKTHROUGH_HTML = BASE_DIR / 'ui_walkthrough.html'
SLSKD_APP_DIR = BASE_DIR / 'slskd'
SLSKD_EXE = SLSKD_APP_DIR / 'slskd.exe'
SLSKD_CONFIG = SLSKD_APP_DIR / 'config' / 'slskd.yml'

app = FastAPI(title='Music_HiRes Dashboard API', version='2.0.0')

if (FRONTEND_DIST / 'assets').exists():
    app.mount('/assets', StaticFiles(directory=str(FRONTEND_DIST / 'assets')), name='assets')

JOB_LOCK = threading.Lock()
JOB_STATE = {
    'running': False,
    'action': None,
    'label': None,
    'started_at': None,
    'exit_code': None,
    'progress': {'current': 0, 'total': 0, 'pct': 0, 'detail': ''},
    'logs': deque(maxlen=400),
    'log_seq': 0,
    'version': 0,
    'process': None,
}

SLSKD_LOCK = threading.Lock()
SLSKD_PROC: Optional[subprocess.Popen] = None
SLSKD_SESSION: Optional[requests.Session] = None

PROGRESS_RE = re.compile(r'\[[#-]+\]\s*(\d+)%\s*\((\d+)/(\d+)\)\s*(.*)')
TRACK_RE = re.compile(r'Track\s+(\d+)/(\d+)\s*\(([\d.]+)%\)\s*\|\s*(.*)')


class RunRequest(BaseModel):
    """Payload for starting a pipeline job."""

    action: str
    limit: int = 0
    dryRun: bool = False
    allowLossy: bool = False
    retryNotFound: bool = False
    downloadDir: str = 'Songs'


class TrackUpdateRequest(BaseModel):
    """Payload for inline track metadata editing."""

    Artist: str
    Song: str
    Album: str = ''


def _slskd_config():
    return {
        'url': os.environ.get('SLSKD_URL', 'http://localhost:5030').rstrip('/'),
        'api_key': os.environ.get('SLSKD_API_KEY', '').strip(),
        'username': os.environ.get('SLSKD_USERNAME', '').strip(),
        'password': os.environ.get('SLSKD_PASSWORD', '').strip(),
    }


def _get_slskd_session(force_refresh=False):
    """Return a cached authenticated requests.Session for slskd."""
    global SLSKD_SESSION
    cfg = _slskd_config()
    with SLSKD_LOCK:
        if SLSKD_SESSION is None or force_refresh:
            SLSKD_SESSION = make_session(
                cfg['url'], cfg['api_key'], cfg['username'], cfg['password']
            )
        return cfg['url'], SLSKD_SESSION


CSV_LOCK = threading.Lock()


def _read_csv_rows(csv_path=CSV_PATH):
    if not csv_path.exists():
        return []
    with CSV_LOCK:
        with open(csv_path, 'r', encoding='utf-8', newline='') as f:
            return list(csv.DictReader(f))


def _write_csv_rows(rows, csv_path=CSV_PATH):
    with CSV_LOCK:
        with open(csv_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES)
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, '') for k in CSV_FIELDNAMES})


def _find_local_audio_file(artist: str, song: str) -> Optional[Path]:
    """Locate a matching local audio file in Songs/ or Music/ for preview/inspection."""
    search_dirs = [BASE_DIR / 'Songs', BASE_DIR / 'Music']
    for d in search_dirs:
        if not d.exists():
            continue
        lossless = find_existing_lossless(d, artist, song)
        if lossless:
            return Path(lossless)

    norm_song = normalize(song)
    if not norm_song:
        return None
    for d in search_dirs:
        if not d.exists():
            continue
        for root, _, files in os.walk(d):
            for fname in files:
                p = Path(root) / fname
                if p.suffix.lower() in AUDIO_EXTENSIONS and norm_song in normalize(p.stem):
                    return p
    return None


def get_library_stats():
    """Return total track count, status counts, and top format counts."""
    rows = _read_csv_rows()
    status_counts = Counter()
    format_counts = Counter()
    for row in rows:
        status = (row.get('Status') or 'Pending').strip() or 'Pending'
        fmt = (row.get('Format') or 'UNKNOWN').strip().upper() or 'UNKNOWN'
        status_counts[status] += 1
        format_counts[fmt] += 1

    return {
        'total': len(rows),
        'statusCounts': dict(status_counts),
        'formatCounts': dict(format_counts.most_common(8)),
    }


def get_filtered_tracks(
    status_filter='',
    fmt_filter='',
    query='',
    sort_by='row',
    sort_dir='asc',
    page=1,
    page_size=50,
):
    """Return paginated, sorted, and filtered track rows from extracted_songs.csv."""
    rows = _read_csv_rows()
    q = query.strip().lower()
    s = status_filter.strip().lower()
    f_filter = fmt_filter.strip().upper()
    formats_counter = Counter()

    matched = []
    for idx, row in enumerate(rows, 1):
        row_status = (row.get('Status') or 'Pending').strip() or 'Pending'
        row_fmt = (row.get('Format') or '').strip().upper()
        if row_fmt:
            formats_counter[row_fmt] += 1

        if s and s != 'all' and row_status.lower() != s:
            continue
        if f_filter and f_filter != 'ALL' and row_fmt != f_filter:
            continue
        if q:
            haystack = (
                f"{row.get('Artist', '')} {row.get('Song', '')} {row.get('Album', '')}"
            ).lower()
            if q not in haystack:
                continue
        matched.append({
            'row': idx,
            'Artist': row.get('Artist', ''),
            'Song': row.get('Song', ''),
            'Album': row.get('Album', ''),
            'Format': row.get('Format', ''),
            'Bitrate': row.get('Bitrate', ''),
            'Sample Rate': row.get('Sample Rate', ''),
            'Status': row_status,
        })

    allowed_sort = {'row', 'Artist', 'Song', 'Album', 'Format', 'Status'}
    sort_key = sort_by if sort_by in allowed_sort else 'row'
    reverse = sort_dir.lower() == 'desc'
    if sort_key == 'row':
        matched.sort(key=lambda x: x['row'], reverse=reverse)
    else:
        matched.sort(key=lambda x: str(x.get(sort_key) or '').lower(), reverse=reverse)

    total = len(matched)
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(max(1, page), total_pages)
    start = (safe_page - 1) * page_size
    end = start + page_size

    return {
        'tracks': matched[start:end],
        'total': total,
        'page': safe_page,
        'pageSize': page_size,
        'totalPages': total_pages,
        'formats': [fmt for fmt, _ in formats_counter.most_common(12)],
    }


def check_slskd_status():
    """Check whether the slskd daemon is reachable and if managed by app.py."""
    url = _slskd_config()['url']
    managed = SLSKD_PROC is not None and SLSKD_PROC.poll() is None
    try:
        r = requests.get(f'{url}/api/v0/application', timeout=1.5)
        return {'online': r.status_code in (200, 401), 'url': url, 'managed': managed}
    except requests.RequestException:
        return {'online': False, 'url': url, 'managed': managed}


def get_slskd_transfers(limit=100):
    """Fetch and summarize active/queued/completed Soulseek downloads from slskd."""
    status = check_slskd_status()
    if not status['online']:
        return {
            'online': False,
            'summary': {
                'total': 0,
                'active': 0,
                'queued': 0,
                'completed': 0,
                'errored': 0,
                'totalSpeedBytes': 0,
            },
            'transfers': [],
        }

    try:
        url, session = _get_slskd_session()
        resp = session.get(f'{url}/api/v0/transfers/downloads', timeout=2.5)
        if resp.status_code == 401:
            url, session = _get_slskd_session(force_refresh=True)
            resp = session.get(f'{url}/api/v0/transfers/downloads', timeout=2.5)
        resp.raise_for_status()
        raw_users = resp.json() or []
    except requests.RequestException as exc:
        return {
            'online': status['online'],
            'error': str(exc),
            'summary': {
                'total': 0,
                'active': 0,
                'queued': 0,
                'completed': 0,
                'errored': 0,
                'totalSpeedBytes': 0,
            },
            'transfers': [],
        }

    items = []
    summary = {
        'total': 0,
        'active': 0,
        'queued': 0,
        'completed': 0,
        'errored': 0,
        'totalSpeedBytes': 0.0,
    }

    for user_entry in raw_users:
        username = user_entry.get('username', '')
        for directory in user_entry.get('directories', []):
            for f in directory.get('files', []):
                state = str(f.get('state') or '')
                state_l = state.lower()
                speed = float(f.get('averageSpeed') or 0)
                pct = float(f.get('percentComplete') or 0)
                filename = str(f.get('filename') or '')
                short_name = Path(filename.replace('\\', '/')).name

                summary['total'] += 1
                if 'inprogress' in state_l or 'initializing' in state_l:
                    summary['active'] += 1
                    summary['totalSpeedBytes'] += speed
                    rank = 0
                elif 'queued' in state_l or 'requested' in state_l:
                    summary['queued'] += 1
                    rank = 1
                elif 'completed, succeeded' in state_l or 'succeeded' in state_l:
                    summary['completed'] += 1
                    rank = 3
                else:
                    summary['errored'] += 1
                    rank = 2

                items.append({
                    'id': f.get('id'),
                    'username': username,
                    'filename': filename,
                    'shortName': short_name,
                    'size': f.get('size') or 0,
                    'bytesTransferred': f.get('bytesTransferred') or 0,
                    'percentComplete': round(pct, 1),
                    'averageSpeed': round(speed, 1),
                    'state': state,
                    'remainingTime': f.get('remainingTime'),
                    '_rank': rank,
                })

    items.sort(key=lambda x: (x['_rank'], -x['percentComplete']))
    for item in items:
        item.pop('_rank', None)

    summary['totalSpeedBytes'] = round(summary['totalSpeedBytes'], 1)
    return {
        'online': True,
        'summary': summary,
        'transfers': items[:limit],
    }


def start_slskd_daemon():
    """Start slskd.exe with explicit workspace config if it is not already running."""
    global SLSKD_PROC, SLSKD_SESSION
    status = check_slskd_status()
    if status['online']:
        return True, 'slskd is already running.', status

    if not SLSKD_EXE.exists() or not SLSKD_CONFIG.exists():
        return False, 'slskd.exe or slskd.yml not found in ./slskd/.', status

    creation_flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    with SLSKD_LOCK:
        SLSKD_SESSION = None
        SLSKD_PROC = subprocess.Popen(
            [
                str(SLSKD_EXE),
                '--app-dir',
                str(SLSKD_APP_DIR),
                '--config',
                str(SLSKD_CONFIG),
            ],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )

    for _ in range(12):
        time.sleep(0.25)
        status = check_slskd_status()
        if status['online']:
            return True, 'slskd started and ready.', status

    return True, 'slskd process launched (still initializing).', check_slskd_status()


def stop_slskd_daemon():
    """Stop slskd.exe (managed process or system-wide slskd.exe on Windows)."""
    global SLSKD_PROC, SLSKD_SESSION
    with SLSKD_LOCK:
        SLSKD_SESSION = None
        proc = SLSKD_PROC
        SLSKD_PROC = None

    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
        return True, 'Stopped managed slskd process.'

    if os.name == 'nt':
        res = subprocess.run(
            ['taskkill', '/IM', 'slskd.exe', '/T', '/F'],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            return True, 'Stopped slskd.exe.'
        return False, (res.stderr or res.stdout or 'slskd.exe is not running.').strip()

    return False, 'No managed slskd process is running.'


def _append_log_locked(line):
    JOB_STATE['log_seq'] += 1
    JOB_STATE['logs'].append({'seq': JOB_STATE['log_seq'], 'text': line})
    JOB_STATE['version'] += 1


def _handle_output_line(line):
    clean = line.strip()
    if not clean:
        return
    with JOB_LOCK:
        m_prog = PROGRESS_RE.search(clean)
        m_track = TRACK_RE.search(clean)
        if m_prog:
            JOB_STATE['progress'] = {
                'pct': int(m_prog.group(1)),
                'current': int(m_prog.group(2)),
                'total': int(m_prog.group(3)),
                'detail': m_prog.group(4).strip(),
            }
            JOB_STATE['version'] += 1
            return
        if m_track:
            JOB_STATE['progress'] = {
                'current': int(m_track.group(1)),
                'total': int(m_track.group(2)),
                'pct': int(float(m_track.group(3))),
                'detail': m_track.group(4).strip(),
            }
        _append_log_locked(clean)


def _stream_process_output(proc):
    try:
        buf = ''
        while True:
            ch = proc.stdout.read(1)
            if not ch:
                if buf.strip():
                    _handle_output_line(buf)
                break
            if ch in ('\n', '\r'):
                if buf.strip():
                    _handle_output_line(buf)
                buf = ''
            else:
                buf += ch
    finally:
        exit_code = proc.wait()
        with JOB_LOCK:
            JOB_STATE['running'] = False
            JOB_STATE['exit_code'] = exit_code
            JOB_STATE['process'] = None
            _append_log_locked(f'[DONE] Process exited with code {exit_code}')


def build_command(action, payload):
    """Map a dashboard action and options into a CLI subprocess command."""
    py = sys.executable
    limit = int(payload.get('limit') or 0)
    dry_run = bool(payload.get('dryRun'))
    allow_lossy = bool(payload.get('allowLossy'))
    retry_not_found = bool(payload.get('retryNotFound'))
    download_dir = str(payload.get('downloadDir') or 'Songs').strip() or 'Songs'

    if action == 'sync_status':
        return 'Sync CSV Status', [
            py, '-u', 'slskd_downloader.py', '--sync-status', '--download-dir', download_dir
        ]

    if action == 'music_csv':
        cmd = [py, '-u', 'music_csv.py', '--dirs', download_dir, '--merge']
        return 'Scan & Merge Library CSV', cmd

    if action == 'clean_metadata':
        cmd = [py, '-u', 'clean_metadata.py']
        if limit > 0:
            cmd.extend(['--limit', str(limit)])
        if dry_run:
            cmd.append('--dry-run')
        return 'Clean & Enrich Metadata', cmd

    if action == 'slskd':
        cmd = [py, '-u', 'slskd_downloader.py', '--download-dir', download_dir]
        if limit > 0:
            cmd.extend(['--limit', str(limit)])
        if dry_run:
            cmd.append('--dry-run')
        if allow_lossy:
            cmd.append('--allow-lossy')
        if retry_not_found:
            cmd.append('--retry-not-found')
        return 'Soulseek Downloader (Primary)', cmd

    if action == 'hybrid':
        cmd = [py, '-u', 'hybrid_downloader.py', '--download-dir', download_dir]
        if limit > 0:
            cmd.extend(['--limit', str(limit)])
        if dry_run:
            cmd.append('--dry-run')
        if retry_not_found:
            cmd.append('--retry-not-found')
        return 'Telegram Downloader (Fallback)', cmd

    raise ValueError(f'Unsupported action: {action}')


def start_job(action, payload):
    """Start a pipeline script subprocess if no job is currently running."""
    with JOB_LOCK:
        if JOB_STATE['running']:
            return False, 'A job is already running.'
        label, cmd = build_command(action, payload)
        JOB_STATE['running'] = True
        JOB_STATE['action'] = action
        JOB_STATE['label'] = label
        JOB_STATE['started_at'] = time.time()
        JOB_STATE['exit_code'] = None
        JOB_STATE['progress'] = {'current': 0, 'total': 0, 'pct': 0, 'detail': 'Starting...'}
        JOB_STATE['logs'].clear()
        _append_log_locked(f"$ {' '.join(cmd)}")

        proc = subprocess.Popen(
            cmd,
            cwd=str(BASE_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1,
        )
        JOB_STATE['process'] = proc

    t = threading.Thread(target=_stream_process_output, args=(proc,), daemon=True)
    t.start()
    return True, label


def stop_job():
    """Terminate the currently running pipeline subprocess."""
    with JOB_LOCK:
        proc = JOB_STATE.get('process')
        if not JOB_STATE['running'] or not proc:
            return False, 'No job is currently running.'
        proc.terminate()
        _append_log_locked('[STOP] Termination signal sent by user.')
        return True, 'Stopping current job...'


def get_job_snapshot(after_seq=0):
    """Return a JSON-safe snapshot of the current job state and recent logs."""
    with JOB_LOCK:
        all_logs = list(JOB_STATE['logs'])
        new_logs = [entry for entry in all_logs if entry['seq'] > after_seq]
        return {
            'running': JOB_STATE['running'],
            'action': JOB_STATE['action'],
            'label': JOB_STATE['label'],
            'started_at': JOB_STATE['started_at'],
            'exit_code': JOB_STATE['exit_code'],
            'progress': dict(JOB_STATE['progress']),
            'logs': [entry['text'] for entry in all_logs],
            'newLogs': new_logs,
            'logSeq': JOB_STATE['log_seq'],
            'version': JOB_STATE['version'],
        }


@app.get('/')
def serve_dashboard():
    if FRONTEND_INDEX.exists():
        return FileResponse(FRONTEND_INDEX, media_type='text/html')
    if not DASHBOARD_HTML.exists():
        raise HTTPException(status_code=404, detail='dashboard.html not found')
    return FileResponse(DASHBOARD_HTML, media_type='text/html')


@app.get('/walkthrough')
def serve_walkthrough():
    if not WALKTHROUGH_HTML.exists():
        raise HTTPException(status_code=404, detail='ui_walkthrough.html not found')
    return FileResponse(WALKTHROUGH_HTML, media_type='text/html')


@app.get('/api/stats')
def api_stats():
    return get_library_stats()


@app.get('/api/tracks')
def api_tracks(
    status: str = Query(default=''),
    fmt: str = Query(default=''),
    q: str = Query(default=''),
    sort_by: str = Query(default='row'),
    sort_dir: str = Query(default='asc'),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=10, le=200),
):
    return get_filtered_tracks(
        status_filter=status,
        fmt_filter=fmt,
        query=q,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@app.get('/api/tracks/{row_num}')
def api_track_detail(row_num: int):
    rows = _read_csv_rows()
    if row_num < 1 or row_num > len(rows):
        raise HTTPException(status_code=404, detail='Track row not found')
    row = rows[row_num - 1]
    artist = row.get('Artist', '')
    song = row.get('Song', '')
    local_file = _find_local_audio_file(artist, song)
    return {
        'row': row_num,
        'Artist': artist,
        'Song': song,
        'Album': row.get('Album', ''),
        'Format': row.get('Format', ''),
        'Bitrate': row.get('Bitrate', ''),
        'Sample Rate': row.get('Sample Rate', ''),
        'Status': (row.get('Status') or 'Pending').strip() or 'Pending',
        'localFile': str(local_file) if local_file else None,
        'hasAudio': local_file is not None,
    }


@app.patch('/api/tracks/{row_num}')
def api_update_track(row_num: int, payload: TrackUpdateRequest):
    rows = _read_csv_rows()
    if row_num < 1 or row_num > len(rows):
        raise HTTPException(status_code=404, detail='Track row not found')
    row = rows[row_num - 1]
    row['Artist'] = payload.Artist.strip()
    row['Song'] = payload.Song.strip()
    row['Album'] = payload.Album.strip()
    _write_csv_rows(rows)
    return {'ok': True, 'track': {'row': row_num, **row}}


@app.get('/api/tracks/{row_num}/audio')
def api_track_audio(row_num: int):
    rows = _read_csv_rows()
    if row_num < 1 or row_num > len(rows):
        raise HTTPException(status_code=404, detail='Track row not found')
    row = rows[row_num - 1]
    local_file = _find_local_audio_file(row.get('Artist', ''), row.get('Song', ''))
    if not local_file or not local_file.exists():
        raise HTTPException(status_code=404, detail='Local audio file not found')
    return FileResponse(local_file)


@app.post('/api/tracks/{row_num}/retry')
def api_retry_track(row_num: int):
    """Clear track from not_found_songs.csv, mark Pending, and queue on Soulseek if online."""
    rows = _read_csv_rows()
    if row_num < 1 or row_num > len(rows):
        raise HTTPException(status_code=404, detail='Track row not found')
    row = rows[row_num - 1]
    artist = row.get('Artist', '').strip()
    song = row.get('Song', '').strip()
    key = (normalize(artist), normalize(song))

    nf_path = BASE_DIR / 'not_found_songs.csv'
    nf_rows = load_not_found_rows(nf_path)
    if key in nf_rows:
        nf_rows.pop(key, None)
        save_not_found_rows(nf_path, nf_rows)

    status = check_slskd_status()
    if not status['online']:
        row['Status'] = 'Pending'
        _write_csv_rows(rows)
        return {
            'ok': True,
            'queued': False,
            'message': 'Marked Pending (start slskd to search immediately).',
            'Status': 'Pending',
        }

    try:
        url, session = _get_slskd_session()
        outcome, detail = search_and_queue(session, url, artist, song, search_wait=8, allow_lossy=False)
        if outcome == 'QUEUED':
            row['Status'] = 'Queued'
            _write_csv_rows(rows)
            return {
                'ok': True,
                'queued': True,
                'message': f'Queued on Soulseek: {detail}',
                'Status': 'Queued',
            }
        row['Status'] = 'Pending'
        _write_csv_rows(rows)
        return {
            'ok': True,
            'queued': False,
            'message': f'No peer match found right now ({outcome}); marked Pending.',
            'Status': 'Pending',
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get('/api/status')
def api_status():
    return {'job': get_job_snapshot(), 'slskd': check_slskd_status()}


@app.post('/api/run')
def api_run(req: RunRequest):
    action = req.action.strip()
    try:
        ok, msg = start_job(action, req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({'ok': ok, 'message': msg}, status_code=200 if ok else 409)


@app.post('/api/stop')
def api_stop():
    ok, msg = stop_job()
    return JSONResponse({'ok': ok, 'message': msg}, status_code=200 if ok else 409)


@app.post('/api/slskd/start')
def api_slskd_start():
    ok, msg, status = start_slskd_daemon()
    return JSONResponse({'ok': ok, 'message': msg, 'slskd': status}, status_code=200 if ok else 500)


@app.post('/api/slskd/stop')
def api_slskd_stop():
    ok, msg = stop_slskd_daemon()
    return JSONResponse(
        {'ok': ok, 'message': msg, 'slskd': check_slskd_status()},
        status_code=200 if ok else 409,
    )


@app.get('/api/slskd/transfers')
def api_slskd_transfers(limit: int = Query(default=100, ge=1, le=300)):
    return get_slskd_transfers(limit=limit)


@app.delete('/api/slskd/transfers/{username}/{transfer_id}')
def api_cancel_slskd_transfer(username: str, transfer_id: str):
    """Cancel or remove an active/queued download in slskd."""
    url, session = _get_slskd_session()
    try:
        resp = session.delete(
            f'{url}/api/v0/transfers/downloads/{username}/{transfer_id}',
            timeout=5,
        )
        if resp.status_code == 401:
            url, session = _get_slskd_session(force_refresh=True)
            resp = session.delete(
                f'{url}/api/v0/transfers/downloads/{username}/{transfer_id}',
                timeout=5,
            )
        if resp.status_code in (200, 204):
            return {'ok': True, 'message': 'Transfer cancelled.'}
        raise HTTPException(status_code=resp.status_code, detail=resp.text or 'Failed to cancel transfer')
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get('/api/stream')
async def api_stream(after: int = Query(default=0, ge=0)):
    """Server-Sent Events stream pushing live job logs, progress, and slskd transfers."""

    async def event_generator():
        last_version = -1
        last_log_seq = after
        last_transfer_tick = 0.0

        init_job = get_job_snapshot(after_seq=after)
        last_version = init_job['version']
        last_log_seq = init_job['logSeq']
        init_payload = {
            'job': init_job,
            'slskd': check_slskd_status(),
            'transfers': get_slskd_transfers(limit=50),
        }
        yield f"event: snapshot\ndata: {json.dumps(init_payload)}\n\n"

        while True:
            await asyncio.sleep(0.4)
            snap = get_job_snapshot(after_seq=last_log_seq)
            if snap['version'] != last_version or snap['newLogs']:
                last_version = snap['version']
                last_log_seq = snap['logSeq']
                yield f"event: job\ndata: {json.dumps(snap)}\n\n"

            now = time.monotonic()
            if now - last_transfer_tick >= 2.0:
                last_transfer_tick = now
                t_payload = {
                    'slskd': check_slskd_status(),
                    'transfers': get_slskd_transfers(limit=50),
                }
                yield f"event: transfers\ndata: {json.dumps(t_payload)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no',
        },
    )


def parse_args():
    parser = argparse.ArgumentParser(description='Run the Music_HiRes FastAPI web dashboard.')
    parser.add_argument('--host', default='127.0.0.1', help='Host to bind (default: 127.0.0.1)')
    parser.add_argument('--port', type=int, default=8080, help='Port to listen on (default: 8080)')
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    print(f'Music_HiRes Dashboard running at http://{args.host}:{args.port}')
    uvicorn.run(app, host=args.host, port=args.port, log_level='warning')
