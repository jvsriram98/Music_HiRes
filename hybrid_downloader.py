import argparse
import asyncio
import csv
import logging
import os
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl.types import DocumentAttributeAudio, DocumentAttributeFilename

# --- CONFIGURATION ---
def load_dotenv(env_path='.env'):
    """Load key=value pairs from a local .env file into os.environ if present."""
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
API_ID = int(os.environ.get('TELEGRAM_API_ID') or 12345678)        # Set in .env or env var
API_HASH = os.environ.get('TELEGRAM_API_HASH') or 'your_api_hash'  # Set in .env or env var
DEFAULT_TARGET = '@deezload2bot'                                    # Telegram channel or bot (e.g. @deezload2bot)
DEFAULT_INLINE_BOT = '@DeezLoadApp'                                # Inline search bot used by DeezLoad
DEFAULT_DOWNLOAD_DIR = r'D:\Music\Download_music'
DEFAULT_CSV_FILE = 'extracted_songs.csv'

# Formats considered already Hi-Res / lossless (skipped during upgrade runs)
HIRES_FORMATS = {'FLAC', 'WAV', 'ALAC', 'AIFF', 'DSD', 'DSF', 'DFF'}
LOSSLESS_EXTENSIONS = {'.flac', '.wav', '.alac', '.aiff', '.dsf', '.dff'}

logging.basicConfig(
    filename='download_log.txt',
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
)


def clean_filename(text):
    if not text:
        return ''
    return re.sub(r'[\\/*?:"<>|]', '', str(text)).strip()


def clean_search_term(text):
    """Strip common website tags, track numbers, and noisy suffixes before searching."""
    if not text:
        return ''
    cleaned = str(text)
    cleaned = re.sub(r'https?://\S+|www\.\S+', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\[[^\]]*\]', '', cleaned)
    cleaned = re.sub(r'\((?:feat\.?|ft\.?|original mix|remix|radio edit|explicit|clean)[^)]*\)', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\b\S+\.(com|pk|org|net|in|co)\b', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'^\d{1,3}\s*[-._]\s*', '', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip(' -_')


def normalize_for_match(text):
    return re.sub(r'[^a-z0-9]+', '', str(text).lower())


def is_hires_format(fmt):
    return str(fmt).strip().upper() in HIRES_FORMATS


def find_existing_lossless(download_dir, artist, song):
    """Check if a lossless file for this artist/song already exists in download_dir."""
    norm_song = normalize_for_match(clean_search_term(song)) or normalize_for_match(song)
    norm_artist = normalize_for_match(clean_search_term(artist))
    if norm_artist.isdigit():
        norm_artist = ''
    if not norm_song or not Path(download_dir).exists():
        return None

    for path in Path(download_dir).rglob('*'):
        if not path.is_file() or path.suffix.lower() not in LOSSLESS_EXTENSIONS:
            continue
        norm_name = normalize_for_match(path.stem)
        if norm_song in norm_name and (not norm_artist or norm_artist in norm_name or norm_name.startswith(norm_song)):
            return path
    return None


def get_document_info(msg):
    """Extract filename and audio metadata from a Telegram message document."""
    if not msg or not msg.document:
        return None, None, None

    filename = None
    title = None
    performer = None
    for attr in msg.document.attributes:
        if isinstance(attr, DocumentAttributeFilename):
            filename = attr.file_name
        elif isinstance(attr, DocumentAttributeAudio):
            title = attr.title
            performer = attr.performer

    mime = (msg.document.mime_type or '').lower()
    is_audio = mime.startswith('audio/') or (
        filename and Path(filename).suffix.lower() in {'.flac', '.wav', '.mp3', '.m4a', '.ogg', '.alac', '.aiff'}
    )
    if not is_audio:
        return None, None, None

    return filename or f'{performer or "Unknown"} - {title or msg.id}', title, performer


def infer_audio_extension(msg, filename):
    """Determine the real audio file extension from filename or MIME type."""
    if filename:
        suffix = Path(filename).suffix.lower()
        if suffix in {'.flac', '.wav', '.mp3', '.m4a', '.ogg', '.alac', '.aiff', '.dsf', '.dff'}:
            return suffix
    mime = (msg.document.mime_type or '').lower() if msg and msg.document else ''
    if 'flac' in mime:
        return '.flac'
    if 'wav' in mime:
        return '.wav'
    if 'mpeg' in mime or 'mp3' in mime:
        return '.mp3'
    if 'mp4' in mime or 'm4a' in mime or 'aac' in mime:
        return '.m4a'
    if 'ogg' in mime:
        return '.ogg'
    return '.flac'


def score_candidate(msg, artist, song):
    """Score a Telegram audio message; higher is a better lossless match."""
    filename, title, performer = get_document_info(msg)
    if not filename:
        return -1

    ext = Path(filename).suffix.lower()
    mime = (msg.document.mime_type or '').lower()
    is_lossless = ext in LOSSLESS_EXTENSIONS or 'flac' in mime or 'wav' in mime

    norm_song = normalize_for_match(song)
    norm_artist = normalize_for_match(artist)
    haystack = normalize_for_match(f'{filename} {title or ""} {performer or ""} {msg.text or ""}')

    if norm_song and norm_song not in haystack:
        return -1

    score = 10
    if is_lossless:
        score += 100
    if norm_artist and norm_artist in haystack:
        score += 20
    return score


def format_progress_bar(current, total, width=24):
    """Render an ML-epoch-style progress bar for terminal output."""
    if total and total > 0:
        ratio = min(current / total, 1.0)
        filled = int(width * ratio)
        bar = '#' * filled + '-' * (width - filled)
        cur_mb = current / (1024 * 1024)
        tot_mb = total / (1024 * 1024)
        return f'[{bar}] {ratio * 100:5.1f}% ({cur_mb:.1f}/{tot_mb:.1f} MB)'
    cur_mb = current / (1024 * 1024)
    return f'[{"#" * 4 + "-" * (width - 4)}] {cur_mb:.1f} MB'


def make_progress_callback(prefix='  Downloading'):
    def _callback(current, total):
        bar = format_progress_bar(current, total)
        print(f'\r{prefix} {bar}', end='', flush=True)
    return _callback


async def search_channel_and_download(client, entity, artist, song, download_dir):
    """Search a Telegram channel/group for a matching lossless audio post and download it."""
    clean_artist = clean_search_term(artist)
    clean_song = clean_search_term(song)
    queries = [q for q in [f'{clean_artist} {clean_song}'.strip(), clean_song] if q]

    best_msg = None
    best_score = -1

    for query in queries:
        print(f'[CHANNEL] Searching "{query}"...', flush=True)
        async for msg in client.iter_messages(entity, search=query, limit=25):
            score = score_candidate(msg, clean_artist, clean_song)
            if score > best_score:
                best_score = score
                best_msg = msg
        if best_score >= 100:
            break

    if not best_msg or best_score < 0:
        return 'NOT_FOUND', None

    filename, _, _ = get_document_info(best_msg)
    ext = Path(filename).suffix.lower() if filename else '.flac'
    target_name = f'{clean_filename(clean_artist)} - {clean_filename(clean_song)}{ext}' if clean_artist else f'{clean_filename(clean_song)}{ext}'
    dest_path = Path(download_dir) / target_name

    if dest_path.exists():
        return 'ALREADY_EXISTS', dest_path

    print(f'[CHANNEL] Match found: {filename} -> {target_name}', flush=True)
    await best_msg.download_media(file=str(dest_path), progress_callback=make_progress_callback('  [CHANNEL]'))
    print()
    return 'DOWNLOADED', dest_path


def pick_inline_result(results, artist, song):
    """Pick the best matching inline query result for artist + song."""
    if not results:
        return None
    norm_song = normalize_for_match(song)
    norm_artist = normalize_for_match(artist)

    best_res = None
    best_score = -1
    for res in results:
        haystack = normalize_for_match(f'{res.title or ""} {res.description or ""}')
        score = 0
        if norm_song and norm_song in haystack:
            score += 50
        if norm_artist and norm_artist in haystack:
            score += 30
        if score > best_score:
            best_score = score
            best_res = res

    return best_res if best_score > 0 else results[0]


RATE_LIMIT_PHRASES = ('please wait', 'too many', 'slow down', 'try again', 'flood', 'search options')


def is_rate_limited_reply(msg):
    """Detect bot cooldown/menu replies so rate-limited tracks aren't marked not-found."""
    text = (getattr(msg, 'text', None) or '').lower()
    if not text:
        return False
    return any(phrase in text for phrase in RATE_LIMIT_PHRASES)


async def request_bot_and_download(
    client,
    entity,
    artist,
    song,
    download_dir,
    inline_bot=DEFAULT_INLINE_BOT,
    timeout_seconds=25,
):
    """Search via @DeezLoadApp inline query (.trk), send to @deezload2bot, and download the audio reply."""
    clean_artist = clean_search_term(artist)
    clean_song = clean_search_term(song)
    if clean_artist.isdigit():
        clean_artist = ''

    queries = list(dict.fromkeys(q for q in [f'{clean_song} {clean_artist}'.strip(), clean_song] if q))
    chosen = None
    for q in queries:
        inline_text = f'.trk {q}'
        print(f'[BOT] Inline search {inline_bot}: "{inline_text}"', flush=True)
        try:
            results = await client.inline_query(inline_bot, inline_text)
        except FloodWaitError as e:
            print(f'[RATE LIMIT] Telegram FloodWait ({e.seconds}s)...', flush=True)
            await asyncio.sleep(e.seconds + 2)
            results = await client.inline_query(inline_bot, inline_text)
        except Exception as e:
            print(f'[BOT] Inline query failed ({e}), falling back to direct message...', flush=True)
            results = None
        if results:
            chosen = pick_inline_result(results, clean_artist, clean_song)
            if chosen:
                print(f'[BOT] Selected: {chosen.title} ({chosen.description or ""})', flush=True)
                break

    if chosen:
        sent = await chosen.click(entity)
    else:
        fallback_query = f'{clean_artist} - {clean_song}'.strip(' -')
        print(f'[BOT] No inline results; sending text: {fallback_query}', flush=True)
        sent = await client.send_message(entity, fallback_query)

    clicked_quality = False
    rate_limited = False
    for sec in range(timeout_seconds):
        print(f'\r  [BOT] Waiting for audio... {sec + 1}/{timeout_seconds}s', end='', flush=True)

        # Check both the sent message itself (DeezLoadApp edits it in-place with audio) and newer replies
        refreshed_sent = await client.get_messages(entity, ids=sent.id)
        replies = await client.get_messages(entity, min_id=sent.id, limit=10)
        candidates = ([refreshed_sent] if refreshed_sent else []) + list(replies)

        best_msg = None
        best_score = -1
        for msg in candidates:
            if msg in replies and is_rate_limited_reply(msg):
                rate_limited = True
            score = score_candidate(msg, clean_artist, clean_song)
            if score > best_score:
                best_score = score
                best_msg = msg

            # If the bot presents a quality button (e.g. FLAC), click it once
            if not clicked_quality and msg and msg.buttons:
                for row in msg.buttons:
                    for btn in row:
                        if 'flac' in (btn.text or '').lower():
                            await btn.click()
                            clicked_quality = True
                            break
                    if clicked_quality:
                        break

        if best_msg and best_score >= 0:
            print()
            filename, _, _ = get_document_info(best_msg)
            ext = infer_audio_extension(best_msg, filename)
            target_name = f'{clean_filename(clean_artist)} - {clean_filename(clean_song)}{ext}' if clean_artist else f'{clean_filename(clean_song)}{ext}'
            dest_path = Path(download_dir) / target_name
            print(f'[BOT] Audio received: {filename} -> {target_name}', flush=True)
            await best_msg.download_media(file=str(dest_path), progress_callback=make_progress_callback('  [BOT]'))
            print()
            return 'DOWNLOADED', dest_path

        if rate_limited:
            print('\n[RATE LIMIT] Bot asked to slow down / showed menu.')
            return 'RATE_LIMITED', None

        await asyncio.sleep(1)

    print()
    return 'NOT_FOUND', None


def scrape_naasongs(fallback_url, target_song, download_dir):
    """Fallback function to scrape 320kbps MP3 from NaaSongs."""
    print(f"[FALLBACK] Searching NaaSongs for '{target_song}'...")
    headers = {'User-Agent': 'Mozilla/5.0'}

    try:
        response = requests.get(fallback_url, headers=headers, timeout=20)
        if response.status_code != 200:
            print('[FALLBACK] Failed to load NaaSongs page.')
            return False

        soup = BeautifulSoup(response.text, 'html.parser')
        mp3_links = [a['href'] for a in soup.find_all('a', href=True) if a['href'].endswith('.mp3')]
        clean_target = target_song.lower().replace(' ', '')

        for link in mp3_links:
            clean_link = link.lower().replace('-', '').replace('_', '')
            if clean_target in clean_link:
                file_name = link.split('/')[-1].replace('%20', ' ')
                file_path = os.path.join(download_dir, file_name)

                if not os.path.exists(file_path):
                    print(f'[FALLBACK] Match found! Downloading: {file_name}')
                    with requests.get(link, headers=headers, stream=True, timeout=30) as r:
                        with open(file_path, 'wb') as f:
                            for chunk in r.iter_content(chunk_size=8192):
                                f.write(chunk)
                    print('[FALLBACK] Download complete!')
                    return True

                print('[FALLBACK] File already exists locally.')
                return True

        print('[FALLBACK] Exact song match not found on the album page.')
        return False
    except Exception as e:
        print(f'[FALLBACK] Error during scraping: {e}')
        return False


def load_not_found_rows(not_found_path):
    """Load existing rows from not_found_songs.csv keyed by normalized (Artist, Song)."""
    existing = {}
    path = Path(not_found_path)
    if not path.exists():
        return existing
    with open(path, 'r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            artist = (row.get('Artist') or '').strip()
            song = (row.get('Song') or '').strip()
            key = (normalize_for_match(artist), normalize_for_match(song))
            if key[1]:
                existing[key] = {
                    'Artist': artist,
                    'Song': song,
                    'Album': (row.get('Album') or '').strip(),
                    'Format': (row.get('Format') or '').strip(),
                }
    return existing


def save_not_found_rows(not_found_path, existing_rows, new_rows):
    """Merge and save not-found tracks without overwriting prior entries."""
    merged = dict(existing_rows)
    for row in new_rows:
        key = (normalize_for_match(row.get('Artist', '')), normalize_for_match(row.get('Song', '')))
        if key[1]:
            merged[key] = row
    with open(not_found_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['Artist', 'Song', 'Album', 'Format'])
        writer.writeheader()
        writer.writerows(merged.values())


def load_upgrade_candidates(csv_path, download_dir, not_found_keys=None):
    """Read extracted_songs.csv and partition into skipped (already Hi-Res/exists/not-found) and pending."""
    pending = []
    skipped_hires = 0
    skipped_existing = 0
    skipped_not_found = 0
    not_found_keys = not_found_keys or set()

    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            artist = (row.get('Artist') or '').strip()
            song = (row.get('Song') or '').strip()
            album = (row.get('Album') or '').strip()
            fmt = (row.get('Format') or '').strip()

            if not song:
                continue

            if is_hires_format(fmt):
                skipped_hires += 1
                continue

            if (normalize_for_match(artist), normalize_for_match(song)) in not_found_keys:
                skipped_not_found += 1
                continue

            if find_existing_lossless(download_dir, artist, song):
                skipped_existing += 1
                continue

            pending.append({'Artist': artist, 'Song': song, 'Album': album, 'Format': fmt})

    return pending, skipped_hires, skipped_existing, skipped_not_found


async def run_deezload_upgrade(args):
    os.makedirs(args.download_dir, exist_ok=True)
    existing_not_found = load_not_found_rows(args.not_found_file)
    skip_keys = set() if args.retry_not_found else set(existing_not_found.keys())

    pending, skipped_hires, skipped_existing, skipped_not_found = load_upgrade_candidates(
        args.csv, args.download_dir, not_found_keys=skip_keys
    )

    if args.limit and args.limit > 0:
        pending = pending[:args.limit]

    print(f'CSV loaded: {args.csv}')
    print(f'Already Hi-Res (skipped): {skipped_hires}')
    print(f'Already downloaded locally (skipped): {skipped_existing}')
    print(f'In {args.not_found_file} (skipped): {skipped_not_found}')
    print(f'Tracks queued for download: {len(pending)}')

    if args.dry_run:
        print('\n[DRY RUN] Preview of tracks to download:')
        for idx, track in enumerate(pending, 1):
            print(f"  {idx}. {track['Artist']} - {track['Song']} (current: {track['Format'] or 'Unknown'})")
        return

    if not pending:
        print('Nothing to download. All tracks are already Hi-Res or downloaded!')
        return

    if API_ID == 12345678 or API_HASH == 'your_api_hash':
        raise SystemExit(
            'Error: Set TELEGRAM_API_ID and TELEGRAM_API_HASH environment variables '
            'or update API_ID / API_HASH in hybrid_downloader.py before running.'
        )

    print('Connecting to Telegram...', flush=True)
    client = TelegramClient('music_session', API_ID, API_HASH, connection_retries=3, timeout=15)
    downloaded = 0
    not_found = []
    errors = 0

    async with client:
        print(f'Telegram connected! Resolving target: {args.target} (mode: {args.mode})', flush=True)
        entity = await client.get_entity(args.target)

        total = len(pending)
        for idx, track in enumerate(pending, 1):
            artist = track['Artist']
            song = track['Song']
            overall_pct = (idx - 1) / total * 100
            print('\n' + '=' * 60)
            print(f"Track {idx}/{total} ({overall_pct:4.1f}%) | {artist} - {song} (current: {track['Format'] or 'Unknown'})", flush=True)

            try:
                status, path = ('NOT_FOUND', None)
                attempts = 3 if args.mode == 'bot' else 1
                for attempt in range(1, attempts + 1):
                    if args.mode == 'channel':
                        status, path = await search_channel_and_download(client, entity, artist, song, args.download_dir)
                    else:
                        status, path = await request_bot_and_download(
                            client, entity, artist, song, args.download_dir, inline_bot=args.inline_bot
                        )
                    if status != 'RATE_LIMITED':
                        break
                    if attempt < attempts:
                        print(f'[COOLDOWN] Waiting {args.cooldown}s before retry {attempt + 1}/{attempts}...', flush=True)
                        await asyncio.sleep(args.cooldown)

                if status == 'DOWNLOADED':
                    downloaded += 1
                    logging.info(f'DOWNLOADED: {artist} - {song} -> {path}')
                elif status == 'ALREADY_EXISTS':
                    logging.info(f'ALREADY_EXISTS: {artist} - {song} -> {path}')
                elif status == 'RATE_LIMITED':
                    errors += 1
                    print('[SKIP] Still rate-limited after retries; NOT adding to not_found_songs.csv.')
                    logging.warning(f'RATE_LIMITED: {artist} - {song}')
                else:
                    not_found.append(track)
                    print(f'[MISS] No matching audio found in {args.target}.')
                    logging.info(f'NOT_FOUND: {artist} - {song}')
            except FloodWaitError as e:
                errors += 1
                print(f'[RATE LIMIT] Telegram FloodWait ({e.seconds}s); pausing...', flush=True)
                logging.warning(f'FLOOD_WAIT: {artist} - {song} | {e.seconds}s')
                await asyncio.sleep(e.seconds + 2)
            except Exception as e:
                errors += 1
                print(f'[ERROR] {artist} - {song}: {e}')
                logging.error(f'ERROR: {artist} - {song} | {e}')

            if idx < total:
                if args.batch_size > 0 and idx % args.batch_size == 0:
                    print(f'\n[PACING] Batch of {args.batch_size} reached; pausing {args.batch_pause}s for bot cooldown...', flush=True)
                    await asyncio.sleep(args.batch_pause)
                else:
                    await asyncio.sleep(args.delay)

    if not_found:
        save_not_found_rows(args.not_found_file, existing_not_found, not_found)

    print('\n' + '=' * 50)
    print('Upgrade run complete!')
    print(f'  Downloaded: {downloaded}')
    print(f'  Not found:  {len(not_found)}' + (f' (saved to {args.not_found_file})' if not_found else ''))
    print(f'  Errors:     {errors}')


async def run_legacy_mode(args):
    """Original songs_list.csv (@deezload2bot + NaaSongs fallback) workflow."""
    os.makedirs(args.download_dir, exist_ok=True)
    if API_ID == 12345678 or API_HASH == 'your_api_hash':
        raise SystemExit(
            'Error: Set TELEGRAM_API_ID and TELEGRAM_API_HASH environment variables '
            'or update API_ID / API_HASH in hybrid_downloader.py before running.'
        )

    print('Connecting to Telegram...', flush=True)
    client = TelegramClient('music_session', API_ID, API_HASH, connection_retries=3, timeout=15)
    async with client:
        print('Telegram connected! Starting legacy hybrid engine...')
        with open(args.csv, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                song_name = (row.get('Song Name') or row.get('Movie/Album') or '').strip()
                primary_link = (row.get('Primary Link') or '').strip()
                fallback_url = (row.get('Fallback Link') or '').strip()
                if not song_name:
                    continue

                print('\n' + '=' * 50)
                print(f'Processing: {song_name}')
                print(f'[PRIMARY] Requesting lossless from {args.target}...')
                await client.send_message(args.target, primary_link)

                bot_response = None
                try:
                    for _ in range(15):
                        await asyncio.sleep(1)
                        messages = await client.get_messages(args.target, limit=1)
                        if messages and messages[0].document:
                            bot_response = messages[0]
                            break

                    if bot_response and bot_response.document:
                        print('[PRIMARY] FLAC/High-Res found! Downloading...')
                        await bot_response.download_media(file=args.download_dir)
                        print('[PRIMARY] Success! Moving to next track.')
                        continue
                    print('[PRIMARY] Bot failed to return an audio file in time.')
                except Exception as e:
                    print(f'[PRIMARY] Telegram Error: {e}')

                print('[SYSTEM] Switching to MP3 Fallback...')
                if fallback_url:
                    scrape_naasongs(fallback_url, song_name, args.download_dir)
                else:
                    print('[SYSTEM] No fallback URL provided in CSV. Skipping track.')


def parse_args():
    parser = argparse.ArgumentParser(
        description='Download non-Hi-Res songs from a Telegram Deezload channel or bot.'
    )
    parser.add_argument('--csv', default=DEFAULT_CSV_FILE, help='Path to input CSV (default: extracted_songs.csv)')
    parser.add_argument('--target', default=DEFAULT_TARGET, help='Telegram channel/bot username or ID (default: @deezload2bot)')
    parser.add_argument('--inline-bot', default=DEFAULT_INLINE_BOT, help='Inline search bot for --mode bot (default: @DeezLoadApp)')
    parser.add_argument(
        '--mode',
        choices=['channel', 'bot', 'legacy'],
        default='bot',
        help='bot: inline search @DeezLoadApp + @deezload2bot; channel: search a Telegram channel; legacy: songs_list.csv flow',
    )
    parser.add_argument('--download-dir', default=DEFAULT_DOWNLOAD_DIR, help='Directory to save downloaded files')
    parser.add_argument('--not-found-file', default='not_found_songs.csv', help='CSV of missed tracks to skip (default: not_found_songs.csv)')
    parser.add_argument('--retry-not-found', action='store_true', help='Retry tracks listed in not_found_songs.csv instead of skipping them')
    parser.add_argument('--delay', type=float, default=4.0, help='Seconds to wait between tracks (default: 4.0)')
    parser.add_argument('--batch-size', type=int, default=20, help='Pause every N tracks to avoid bot rate limits (default: 20, 0 to disable)')
    parser.add_argument('--batch-pause', type=int, default=45, help='Seconds to pause after each batch (default: 45)')
    parser.add_argument('--cooldown', type=int, default=60, help='Seconds to wait when bot returns a rate-limit message (default: 60)')
    parser.add_argument('--limit', type=int, default=0, help='Optional max number of tracks to process')
    parser.add_argument('--dry-run', action='store_true', help='Preview tracks to download without connecting to Telegram')
    return parser.parse_args()


def main():
    args = parse_args()
    if args.mode == 'legacy':
        asyncio.run(run_legacy_mode(args))
    else:
        asyncio.run(run_deezload_upgrade(args))


if __name__ == '__main__':
    main()
