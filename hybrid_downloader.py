import argparse
import asyncio
import csv
import logging
import os
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from telethon.sync import TelegramClient
from telethon.tl.types import DocumentAttributeAudio, DocumentAttributeFilename

# --- CONFIGURATION ---
API_ID = int(os.environ.get('TELEGRAM_API_ID', 12345678))          # Replace with your Telegram API ID
API_HASH = os.environ.get('TELEGRAM_API_HASH', 'your_api_hash')    # Replace with your Telegram API Hash
DEFAULT_TARGET = '@deezload'                                       # Telegram channel or bot (e.g. @deezload or @deezload2bot)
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
    """Strip common website tags and noisy suffixes from MP3 tags before searching."""
    if not text:
        return ''
    cleaned = str(text)
    cleaned = re.sub(r'https?://\S+|www\.\S+', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\[[^\]]*(mp3|southmp3|sensongs|songslover|farskids)[^\]]*\]', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\b\S+\.(com|pk|org|net|in|co)\b', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip(' -_')


def normalize_for_match(text):
    return re.sub(r'[^a-z0-9]+', '', str(text).lower())


def is_hires_format(fmt):
    return str(fmt).strip().upper() in HIRES_FORMATS


def find_existing_lossless(download_dir, artist, song):
    """Check if a lossless file for this artist/song already exists in download_dir."""
    norm_song = normalize_for_match(song)
    norm_artist = normalize_for_match(artist)
    if not norm_song:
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


async def search_channel_and_download(client, entity, artist, song, download_dir):
    """Search a Telegram channel/group for a matching lossless audio post and download it."""
    clean_artist = clean_search_term(artist)
    clean_song = clean_search_term(song)
    queries = [q for q in [f'{clean_artist} {clean_song}'.strip(), clean_song] if q]

    best_msg = None
    best_score = -1

    for query in queries:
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

    print(f'[CHANNEL] Match found: {filename} -> downloading as {target_name}')
    await best_msg.download_media(file=str(dest_path))
    return 'DOWNLOADED', dest_path


async def request_bot_and_download(client, entity, artist, song, download_dir, timeout_seconds=20):
    """Send a search query to a Telegram bot (e.g. @deezload2bot) and download the audio reply."""
    clean_artist = clean_search_term(artist)
    clean_song = clean_search_term(song)
    query = f'{clean_artist} - {clean_song}'.strip(' -')

    print(f'[BOT] Requesting: {query}')
    sent = await client.send_message(entity, query)

    for _ in range(timeout_seconds):
        await asyncio.sleep(1)
        messages = await client.get_messages(entity, min_id=sent.id, limit=10)
        best_msg = None
        best_score = -1
        for msg in messages:
            score = score_candidate(msg, clean_artist, clean_song)
            if score > best_score:
                best_score = score
                best_msg = msg

        if best_msg and best_score >= 0:
            filename, _, _ = get_document_info(best_msg)
            ext = Path(filename).suffix.lower() if filename else '.flac'
            target_name = f'{clean_filename(clean_artist)} - {clean_filename(clean_song)}{ext}' if clean_artist else f'{clean_filename(clean_song)}{ext}'
            dest_path = Path(download_dir) / target_name
            print(f'[BOT] Audio received: {filename} -> downloading as {target_name}')
            await best_msg.download_media(file=str(dest_path))
            return 'DOWNLOADED', dest_path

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


def load_upgrade_candidates(csv_path, download_dir):
    """Read extracted_songs.csv and partition into skipped (already Hi-Res/exists) and pending."""
    pending = []
    skipped_hires = 0
    skipped_existing = 0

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

            if find_existing_lossless(download_dir, artist, song):
                skipped_existing += 1
                continue

            pending.append({'Artist': artist, 'Song': song, 'Album': album, 'Format': fmt})

    return pending, skipped_hires, skipped_existing


async def run_deezload_upgrade(args):
    os.makedirs(args.download_dir, exist_ok=True)
    pending, skipped_hires, skipped_existing = load_upgrade_candidates(args.csv, args.download_dir)

    if args.limit and args.limit > 0:
        pending = pending[:args.limit]

    print(f'CSV loaded: {args.csv}')
    print(f'Already Hi-Res (skipped): {skipped_hires}')
    print(f'Already downloaded locally (skipped): {skipped_existing}')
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

    client = TelegramClient('music_session', API_ID, API_HASH)
    downloaded = 0
    not_found = []
    errors = 0

    async with client:
        print(f'Telegram connected! Resolving target: {args.target} (mode: {args.mode})')
        entity = await client.get_entity(args.target)

        for idx, track in enumerate(pending, 1):
            artist = track['Artist']
            song = track['Song']
            print('\n' + '=' * 50)
            print(f"[{idx}/{len(pending)}] {artist} - {song} (current: {track['Format'] or 'Unknown'})")

            try:
                if args.mode == 'channel':
                    status, path = await search_channel_and_download(client, entity, artist, song, args.download_dir)
                else:
                    status, path = await request_bot_and_download(client, entity, artist, song, args.download_dir)

                if status == 'DOWNLOADED':
                    downloaded += 1
                    logging.info(f'DOWNLOADED: {artist} - {song} -> {path}')
                elif status == 'ALREADY_EXISTS':
                    logging.info(f'ALREADY_EXISTS: {artist} - {song} -> {path}')
                else:
                    not_found.append(track)
                    print(f'[MISS] No matching audio found in {args.target}.')
                    logging.info(f'NOT_FOUND: {artist} - {song}')
            except Exception as e:
                errors += 1
                print(f'[ERROR] {artist} - {song}: {e}')
                logging.error(f'ERROR: {artist} - {song} | {e}')

            await asyncio.sleep(1.5)

    if not_found:
        with open('not_found_songs.csv', 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['Artist', 'Song', 'Album', 'Format'])
            writer.writeheader()
            writer.writerows(not_found)

    print('\n' + '=' * 50)
    print('Upgrade run complete!')
    print(f'  Downloaded: {downloaded}')
    print(f'  Not found:  {len(not_found)}' + (' (saved to not_found_songs.csv)' if not_found else ''))
    print(f'  Errors:     {errors}')


async def run_legacy_mode(args):
    """Original songs_list.csv (@deezload2bot + NaaSongs fallback) workflow."""
    os.makedirs(args.download_dir, exist_ok=True)
    if API_ID == 12345678 or API_HASH == 'your_api_hash':
        raise SystemExit(
            'Error: Set TELEGRAM_API_ID and TELEGRAM_API_HASH environment variables '
            'or update API_ID / API_HASH in hybrid_downloader.py before running.'
        )

    client = TelegramClient('music_session', API_ID, API_HASH)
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
    parser.add_argument('--target', default=DEFAULT_TARGET, help='Telegram channel/bot username or ID (default: @deezload)')
    parser.add_argument(
        '--mode',
        choices=['channel', 'bot', 'legacy'],
        default='channel',
        help='channel: search a Telegram channel; bot: query a Telegram bot; legacy: original songs_list.csv flow',
    )
    parser.add_argument('--download-dir', default=DEFAULT_DOWNLOAD_DIR, help='Directory to save downloaded files')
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
