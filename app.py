"""Local web dashboard server for the Music_HiRes pipeline."""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from music_utils import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / 'extracted_songs.csv'
DASHBOARD_HTML = BASE_DIR / 'dashboard.html'
WALKTHROUGH_HTML = BASE_DIR / 'ui_walkthrough.html'

JOB_LOCK = threading.Lock()
JOB_STATE = {
    'running': False,
    'action': None,
    'label': None,
    'started_at': None,
    'exit_code': None,
    'progress': {'current': 0, 'total': 0, 'pct': 0, 'detail': ''},
    'logs': deque(maxlen=250),
    'process': None,
}

PROGRESS_RE = re.compile(r'\[[#-]+\]\s*(\d+)%\s*\((\d+)/(\d+)\)\s*(.*)')
TRACK_RE = re.compile(r'Track\s+(\d+)/(\d+)\s*\(([\d.]+)%\)\s*\|\s*(.*)')


def _read_csv_rows(csv_path=CSV_PATH):
    if not csv_path.exists():
        return []
    with open(csv_path, 'r', encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def get_library_stats():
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


def get_filtered_tracks(status_filter='', query='', limit=150):
    rows = _read_csv_rows()
    q = query.strip().lower()
    s = status_filter.strip().lower()
    matched = []
    for idx, row in enumerate(rows, 1):
        row_status = (row.get('Status') or 'Pending').strip()
        if s and s != 'all' and row_status.lower() != s:
            continue
        if q:
            haystack = f"{row.get('Artist', '')} {row.get('Song', '')} {row.get('Album', '')}".lower()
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
        if len(matched) >= limit:
            break
    return matched


def check_slskd_status():
    url = os.environ.get('SLSKD_URL', 'http://localhost:5030').rstrip('/')
    try:
        r = requests.get(f'{url}/api/v0/application', timeout=1.5)
        return {'online': r.status_code in (200, 401), 'url': url}
    except requests.RequestException:
        return {'online': False, 'url': url}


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
            JOB_STATE['logs'].append(f'[DONE] Process exited with code {exit_code}')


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
            return
        if m_track:
            JOB_STATE['progress'] = {
                'current': int(m_track.group(1)),
                'total': int(m_track.group(2)),
                'pct': int(float(m_track.group(3))),
                'detail': m_track.group(4).strip(),
            }
        JOB_STATE['logs'].append(clean)


def build_command(action, payload):
    py = sys.executable
    limit = int(payload.get('limit') or 0)
    dry_run = bool(payload.get('dryRun'))
    allow_lossy = bool(payload.get('allowLossy'))
    retry_not_found = bool(payload.get('retryNotFound'))
    download_dir = str(payload.get('downloadDir') or 'Songs').strip() or 'Songs'

    if action == 'sync_status':
        return 'Sync CSV Status', [py, '-u', 'slskd_downloader.py', '--sync-status', '--download-dir', download_dir]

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
        JOB_STATE['logs'].append(f"$ {' '.join(cmd)}")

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
    with JOB_LOCK:
        proc = JOB_STATE.get('process')
        if not JOB_STATE['running'] or not proc:
            return False, 'No job is currently running.'
        proc.terminate()
        JOB_STATE['logs'].append('[STOP] Termination signal sent by user.')
        return True, 'Stopping current job...'


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, data, status=200):
        body = json.dumps(data).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html_path):
        content = html_path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == '/':
            if DASHBOARD_HTML.exists():
                self._send_html(DASHBOARD_HTML)
            else:
                self._send_json({'error': 'dashboard.html not found'}, status=404)
            return

        if parsed.path == '/walkthrough':
            if WALKTHROUGH_HTML.exists():
                self._send_html(WALKTHROUGH_HTML)
            else:
                self._send_json({'error': 'ui_walkthrough.html not found'}, status=404)
            return

        if parsed.path == '/api/stats':
            self._send_json(get_library_stats())
            return

        if parsed.path == '/api/tracks':
            qs = parse_qs(parsed.query)
            status_f = qs.get('status', [''])[0]
            q = qs.get('q', [''])[0]
            limit = min(500, max(1, int(qs.get('limit', ['150'])[0])))
            self._send_json({'tracks': get_filtered_tracks(status_f, q, limit)})
            return

        if parsed.path == '/api/status':
            with JOB_LOCK:
                job_snapshot = {
                    'running': JOB_STATE['running'],
                    'action': JOB_STATE['action'],
                    'label': JOB_STATE['label'],
                    'started_at': JOB_STATE['started_at'],
                    'exit_code': JOB_STATE['exit_code'],
                    'progress': dict(JOB_STATE['progress']),
                    'logs': list(JOB_STATE['logs']),
                }
            self._send_json({'job': job_snapshot, 'slskd': check_slskd_status()})
            return

        self._send_json({'error': 'Not found'}, status=404)

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(length) if length > 0 else b'{}'
        try:
            payload = json.loads(raw.decode('utf-8'))
        except json.JSONDecodeError:
            self._send_json({'error': 'Invalid JSON'}, status=400)
            return

        if parsed.path == '/api/run':
            action = str(payload.get('action') or '').strip()
            try:
                ok, msg = start_job(action, payload)
                self._send_json({'ok': ok, 'message': msg}, status=200 if ok else 409)
            except ValueError as e:
                self._send_json({'ok': False, 'error': str(e)}, status=400)
            return

        if parsed.path == '/api/stop':
            ok, msg = stop_job()
            self._send_json({'ok': ok, 'message': msg}, status=200 if ok else 409)
            return

        self._send_json({'error': 'Not found'}, status=404)


def parse_args():
    parser = argparse.ArgumentParser(description='Run the Music_HiRes local web dashboard.')
    parser.add_argument('--host', default='127.0.0.1', help='Host to bind (default: 127.0.0.1)')
    parser.add_argument('--port', type=int, default=8080, help='Port to listen on (default: 8080)')
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f'Music_HiRes Dashboard running at http://{args.host}:{args.port}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nShutting down dashboard...')
        server.server_close()
