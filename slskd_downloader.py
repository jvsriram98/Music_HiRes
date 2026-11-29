import argparse
import csv
import logging
import os
import re
import time
import uuid
from pathlib import Path

import requests

HIRES_FORMATS = {'FLAC', 'WAV', 'ALAC', 'AIFF', 'DSD', 'DSF', 'DFF'}
LOSSLESS_EXTENSIONS = {'.flac', '.wav', '.alac', '.aiff', '.dsf', '.dff'}
LOSSY_EXTENSIONS = {'.mp3', '.m4a', '.ogg'}


def load_dotenv(env_path='.env'):
    path = Path(env_path)
    if not path.exists():
        return
    for raw_line in path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv()

logging.basicConfig(
    filename='slskd_download_log.txt',
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
)


def clean_search_term(text):
    if not text:
        return ''
    cleaned = str(text)
    cleaned = re.sub(r'https?://\S+|www\.\S+', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\[[^\]]*\]', '', cleaned)
    cleaned = re.sub(r'\((?:feat\.?|ft\.?|original mix|remix|radio edit|explicit|clean)[^)]*\)', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\b\S+\.(com|pk|org|net|in|co|ru|eu|to)\b', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'^\d{1,3}\s*[-._]\s*', '', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip(' -_')


def normalize(text):
    return re.sub(r'[^a-z0-9]+', '', str(text or '').lower())


def is_hires_format(fmt):
    return str(fmt).strip().upper() in HIRES_FORMATS


def find_existing_lossless(download_dir, artist, song):
    norm_song = normalize(clean_search_term(song)) or normalize(song)
    norm_artist = normalize(clean_search_term(artist))
    if norm_artist.isdigit():
        norm_artist = ''
    if not norm_song or not Path(download_dir).exists():
        return None
    for path in Path(download_dir).rglob('*'):
        if not path.is_file() or path.suffix.lower() not in LOSSLESS_EXTENSIONS:
            continue
        norm_name = normalize(path.stem)
        if norm_song in norm_name and (not norm_artist or norm_artist in norm_name or norm_name.startswith(norm_song)):
            return path
    return None


def load_not_found_rows(not_found_path):
    existing = {}
    path = Path(not_found_path)
    if not path.exists():
        return existing
    with open(path, 'r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            artist = (row.get('Artist') or '').strip()
            song = (row.get('Song') or '').strip()
            key = (normalize(artist), normalize(song))
            if key[1]:
                existing[key] = {
                    'Artist': artist,
                    'Song': song,
                    'Album': (row.get('Album') or '').strip(),
                    'Format': (row.get('Format') or '').strip(),
                }
    return existing


def save_not_found_rows(not_found_path, existing_rows, new_rows):
    merged = dict(existing_rows)
    for row in new_rows:
        key = (normalize(row.get('Artist', '')), normalize(row.get('Song', '')))
        if key[1]:
            merged[key] = row
    with open(not_found_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['Artist', 'Song', 'Album', 'Format'])
        writer.writeheader()
        writer.writerows(merged.values())


def load_candidates(csv_path, download_dir, not_found_keys):
    pending = []
    skipped_hires = 0
    skipped_existing = 0
    skipped_not_found = 0

    with open(csv_path, 'r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            artist = (row.get('Artist') or '').strip()
            song = (row.get('Song') or '').strip()
            album = (row.get('Album') or '').strip()
            fmt = (row.get('Format') or '').strip()
            if not song:
                continue
            if is_hires_format(fmt):
                skipped_hires += 1
                continue
            if (normalize(artist), normalize(song)) in not_found_keys:
                skipped_not_found += 1
                continue
            if find_existing_lossless(download_dir, artist, song):
                skipped_existing += 1
                continue
            pending.append({'Artist': artist, 'Song': song, 'Album': album, 'Format': fmt})

    return pending, skipped_hires, skipped_existing, skipped_not_found


def make_session(base_url, api_key, username, password):
    session = requests.Session()
    if api_key:
        session.headers.update({'X-API-Key': api_key})
        return session

    if username and password:
        resp = session.post(
            f'{base_url}/api/v0/session',
            json={'username': username, 'password': password},
            timeout=10,
        )
        resp.raise_for_status()
        token = resp.json().get('token')
        if token:
            session.headers.update({'Authorization': f'Bearer {token}'})
    return session


def clean_artist_for_search(artist):
    """Simplify collaborative/featured artist strings for broader Soulseek search."""
    cleaned = clean_search_term(artist)
    if cleaned.isdigit():
        return ''
    cleaned = re.split(r'\s+(?:feat\.?|ft\.?|featuring|vs\.?)\s+|[,&/]', cleaned, maxsplit=1, flags=re.IGNORECASE)[0]
    return cleaned.strip(' -_')


def pick_ranked_peer_files(responses, artist, song, allow_lossy=False, max_candidates=10):
    norm_song = normalize(clean_search_term(song))
    norm_artist = normalize(clean_artist_for_search(artist))
    allowed_exts = LOSSLESS_EXTENSIONS | (LOSSY_EXTENSIONS if allow_lossy else set())

    candidates = []
    for peer in responses:
        username = peer.get('username')
        has_free_slot = bool(peer.get('hasFreeUploadSlot'))
        queue_len = peer.get('queueLength') or 0
        speed = peer.get('uploadSpeed') or 0

        for fobj in peer.get('files', []):
            fname = fobj.get('filename', '')
            ext = Path(fname.replace('\\', '/')).suffix.lower()
            if ext not in allowed_exts:
                continue

            norm_path = normalize(fname)
            if norm_song and norm_song not in norm_path:
                continue
            if norm_artist and len(norm_artist) >= 3 and norm_artist not in norm_path:
                continue

            score = 0
            if ext in LOSSLESS_EXTENSIONS:
                score += 1000
            if ext == '.flac':
                score += 100
            if (fobj.get('bitDepth') or 0) >= 24:
                score += 50
            if norm_artist and norm_artist in norm_path:
                score += 200
            if has_free_slot:
                score += 150
            else:
                score -= min(queue_len, 50)
            score += min(speed // 100_000, 50)

            candidates.append((score, username, fobj, speed, has_free_slot, queue_len))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[:max_candidates]


def strip_parens(text):
    return re.sub(r'\([^)]*\)', '', str(text or '')).strip(' -_')


def search_and_queue(session, base_url, artist, song, search_wait=12, allow_lossy=False):
    clean_artist = clean_artist_for_search(artist)
    clean_song = strip_parens(clean_search_term(song)) or clean_search_term(song)

    queries = list(dict.fromkeys(q for q in [f'{clean_artist} {clean_song}'.strip(), clean_song] if q))

    for query in queries:
        print(f'[SLSKD] Searching: "{query}"...', flush=True)
        search_id = None
        for attempt in range(3):
            resp = session.post(
                f'{base_url}/api/v0/searches',
                json={'id': str(uuid.uuid4()), 'searchText': query},
                timeout=15,
            )
            if resp.status_code == 409:
                wait_s = 10 * (attempt + 1)
                print(f'[SLSKD] 409 Conflict (search busy), waiting {wait_s}s and retrying...', flush=True)
                time.sleep(wait_s)
                continue
            resp.raise_for_status()
            search_id = resp.json()['id']
            break

        if not search_id:
            raise requests.HTTPError('409 Conflict persisted after retries')

        responses = []
        for sec in range(search_wait):
            time.sleep(1)
            res = session.get(
                f'{base_url}/api/v0/searches/{search_id}',
                params={'includeResponses': 'true'},
                timeout=15,
            )
            res.raise_for_status()
            data = res.json()
            responses = data.get('responses', [])
            if data.get('state') == 'Completed' and sec >= 4:
                break

        total_files = sum(len(p.get('files', [])) for p in responses)
        print(f'[SLSKD] Received {len(responses)} peer responses ({total_files} files)', flush=True)

        matches = pick_ranked_peer_files(responses, clean_artist, clean_song, allow_lossy=allow_lossy, max_candidates=10)
        for _, username, fobj, speed, free_slot, qlen in matches:
            fname = fobj['filename'].replace('\\', '/').split('/')[-1]
            size_mb = (fobj.get('size') or 0) / (1024 * 1024)
            slot_info = 'free slot' if free_slot else f'queue {qlen}'
            print(f'[SLSKD] Queuing from {username} ({slot_info}, {size_mb:.1f} MB): {fname}', flush=True)

            try:
                dl_resp = session.post(
                    f'{base_url}/api/v0/transfers/downloads/{username}',
                    json=[{'filename': fobj['filename'], 'size': fobj['size']}],
                    timeout=15,
                )
                dl_resp.raise_for_status()
                return 'QUEUED', fname
            except requests.HTTPError as e:
                print(f'[SLSKD] Peer {username} failed ({e.response.status_code}), trying next peer...', flush=True)
                continue

    return 'NOT_FOUND', None


def parse_args():
    parser = argparse.ArgumentParser(description='Search and queue non-Hi-Res tracks automatically via slskd.')
    parser.add_argument('--csv', default='extracted_songs.csv', help='Input CSV path (default: extracted_songs.csv)')
    parser.add_argument('--download-dir', default='Songs', help='Local folder to check for existing lossless files (default: Songs)')
    parser.add_argument('--not-found-file', default='not_found_songs.csv', help='CSV of missed tracks to skip (default: not_found_songs.csv)')
    parser.add_argument('--retry-not-found', action='store_true', help='Retry tracks listed in not_found_songs.csv')
    parser.add_argument('--url', default=os.environ.get('SLSKD_URL', 'http://localhost:5030'), help='slskd base URL (default: http://localhost:5030)')
    parser.add_argument('--api-key', default=os.environ.get('SLSKD_API_KEY', ''), help='slskd API key (or set SLSKD_API_KEY in .env)')
    parser.add_argument('--username', default=os.environ.get('SLSKD_USERNAME', 'slskd'), help='slskd web username if not using API key')
    parser.add_argument('--password', default=os.environ.get('SLSKD_PASSWORD', 'slskd'), help='slskd web password if not using API key')
    parser.add_argument('--search-wait', type=int, default=12, help='Seconds to wait for peer search results (default: 12)')
    parser.add_argument('--delay', type=float, default=2.0, help='Seconds between searches (default: 2.0)')
    parser.add_argument('--limit', type=int, default=0, help='Max number of tracks to process')
    parser.add_argument('--allow-lossy', action='store_true', help='Also allow MP3/M4A if no lossless match exists')
    parser.add_argument('--dry-run', action='store_true', help='Preview queued tracks without connecting to slskd')
    return parser.parse_args()


def main():
    args = parse_args()
    base_url = args.url.rstrip('/')
    existing_not_found = load_not_found_rows(args.not_found_file)
    skip_keys = set() if args.retry_not_found else set(existing_not_found.keys())

    pending, skipped_hires, skipped_existing, skipped_not_found = load_candidates(
        args.csv, args.download_dir, skip_keys
    )
    if args.limit and args.limit > 0:
        pending = pending[:args.limit]

    print(f'CSV loaded: {args.csv}')
    print(f'Already Hi-Res (skipped): {skipped_hires}')
    print(f'Already downloaded locally (skipped): {skipped_existing}')
    print(f'In {args.not_found_file} (skipped): {skipped_not_found}')
    print(f'Tracks queued for slskd: {len(pending)}')

    if args.dry_run:
        for idx, t in enumerate(pending, 1):
            print(f"  {idx}. {t['Artist']} - {t['Song']} ({t['Format'] or 'Unknown'})")
        return

    if not pending:
        print('Nothing to queue!')
        return

    try:
        session = make_session(base_url, args.api_key, args.username, args.password)
        session.get(f'{base_url}/api/v0/application', timeout=5).raise_for_status()
    except Exception as e:
        raise SystemExit(
            f'Could not connect to slskd at {base_url} ({e}).\n'
            'Make sure slskd is running and check SLSKD_API_KEY or SLSKD_USERNAME/SLSKD_PASSWORD.'
        )

    queued = 0
    not_found = []
    errors = 0

    for idx, track in enumerate(pending, 1):
        artist, song = track['Artist'], track['Song']
        print('\n' + '=' * 60)
        print(f"Track {idx}/{len(pending)} ({(idx - 1) / len(pending) * 100:4.1f}%) | {artist} - {song}", flush=True)
        try:
            status, fname = search_and_queue(
                session, base_url, artist, song, search_wait=args.search_wait, allow_lossy=args.allow_lossy
            )
            if status == 'QUEUED':
                queued += 1
                logging.info(f'QUEUED: {artist} - {song} -> {fname}')
            else:
                not_found.append(track)
                print('[MISS] No matching lossless file found on Soulseek.')
                logging.info(f'NOT_FOUND: {artist} - {song}')
        except Exception as e:
            errors += 1
            print(f'[ERROR] {artist} - {song}: {e}')
            logging.error(f'ERROR: {artist} - {song} | {e}')

        if idx < len(pending):
            time.sleep(args.delay)

    if not_found:
        save_not_found_rows(args.not_found_file, existing_not_found, not_found)

    print('\n' + '=' * 50)
    print('slskd run complete!')
    print(f'  Queued for download: {queued} (check slskd web UI at {base_url} for live transfer progress)')
    print(f'  Not found:           {len(not_found)}')
    print(f'  Errors:              {errors}')


if __name__ == '__main__':
    main()
