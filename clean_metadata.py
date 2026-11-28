import argparse
import csv
import re
import shutil
import time
from pathlib import Path

import requests

ITUNES_SEARCH_URL = 'https://itunes.apple.com/search'
HIRES_FORMATS = {'FLAC', 'WAV', 'ALAC', 'AIFF', 'DSD', 'DSF', 'DFF'}


def clean_text(text):
    """Strip website tags, leading track numbers, and noisy suffixes."""
    if not text:
        return ''
    cleaned = str(text)
    cleaned = re.sub(r'https?://\S+|www\.\S+|http[a-z0-9.-]+\.[a-z]{2,}\S*', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\[[^\]]*\]', '', cleaned)
    cleaned = re.sub(r'\b\S+\.(com|pk|org|net|in|co|ru|eu|to)\b', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'^\d{1,3}\s*[-._]\s*', '', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip(' -_')


def strip_paren_tags(text):
    return re.sub(r'\([^)]*\)', '', text or '').strip(' -_')


def normalize(text):
    return re.sub(r'[^a-z0-9]+', '', str(text or '').lower())


def is_placeholder_row(artist, song):
    return normalize(artist) == 'artist' and bool(re.match(r'^track\s*\d+$', str(song or '').strip(), re.IGNORECASE))


def parse_numeric(value):
    match = re.search(r'\d+', str(value or ''))
    return int(match.group()) if match else 0


def quality_rank(row):
    fmt = str(row.get('Format', '')).strip().upper()
    return (1 if fmt in HIRES_FORMATS else 0, parse_numeric(row.get('Sample Rate', 0)), parse_numeric(row.get('Bitrate', 0)))


def query_itunes(session, term):
    for attempt in range(3):
        try:
            resp = session.get(
                ITUNES_SEARCH_URL,
                params={'term': term, 'entity': 'song', 'limit': 5},
                timeout=10,
            )
            if resp.status_code in (403, 429):
                time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code != 200:
                return []
            return resp.json().get('results', [])
        except requests.RequestException:
            time.sleep(1)
    return []


def pick_best_itunes_match(results, orig_artist, orig_song, clean_artist, clean_song):
    norm_song = normalize(strip_paren_tags(clean_song)) or normalize(clean_song)
    norm_artist = normalize(clean_artist)
    norm_orig_all = normalize(f'{orig_artist} {orig_song}')

    best = None
    best_score = 0
    for item in results:
        track_name = item.get('trackName', '')
        artist_name = item.get('artistName', '')
        norm_res_song = normalize(strip_paren_tags(track_name)) or normalize(track_name)
        norm_res_artist = normalize(artist_name)

        if not norm_res_song or not norm_song:
            continue

        score = 0
        if norm_res_song == norm_song:
            score += 60
        elif norm_song in norm_res_song or norm_res_song in norm_song:
            score += 35
        else:
            continue

        if norm_artist and (norm_artist in norm_res_artist or norm_res_artist in norm_artist):
            score += 40
        elif norm_res_artist and norm_res_artist in norm_orig_all:
            score += 35

        if score > best_score:
            best_score = score
            best = item

    # Require at least a solid song match (plus artist hint if available)
    if best and best_score >= 60:
        return best
    return None


def lookup_track_metadata(session, orig_artist, orig_song):
    clean_song = clean_text(orig_song)
    clean_artist = clean_text(orig_artist)
    if clean_artist.isdigit():
        clean_artist = ''

    # If song already starts with "Artist - Title", strip the duplicate artist prefix
    if clean_artist and clean_song.lower().startswith(clean_artist.lower() + ' - '):
        clean_song = clean_song[len(clean_artist) + 3 :].strip()

    base_song = strip_paren_tags(clean_song) or clean_song

    # Check if "(Feat. X)" is in the song; if so, also try searching without the wrong artist
    queries = []
    if clean_artist:
        queries.append(f'{base_song} {clean_artist}')
    queries.append(base_song)
    queries = list(dict.fromkeys(q for q in queries if q))

    for term in queries:
        results = query_itunes(session, term)
        match = pick_best_itunes_match(results, orig_artist, orig_song, clean_artist, clean_song)
        if match:
            return (
                clean_text(match.get('artistName')) or clean_artist or orig_artist,
                clean_text(match.get('trackName')) or clean_song or orig_song,
                clean_text(match.get('collectionName')) or 'Unknown Album',
                True,
            )

    return clean_artist or orig_artist, clean_song or orig_song, None, False


def clean_csv_metadata(csv_path, output_path=None, limit=0, clean_all=False, dry_run=False, no_backup=False):
    src = Path(csv_path)
    if not src.exists():
        raise SystemExit(f'CSV not found: {src}')

    with open(src, 'r', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))

    session = requests.Session()
    session.headers.update({'User-Agent': 'MusicHiRes-MetadataCleaner/1.0'})

    cleaned_rows = []
    removed_placeholders = 0
    updated_count = 0
    checked_count = 0

    to_process = [
        r for r in rows
        if not is_placeholder_row(r.get('Artist', ''), r.get('Song', ''))
        and (clean_all or str(r.get('Format', '')).strip().upper() not in HIRES_FORMATS)
    ]
    total_to_lookup = min(len(to_process), limit) if limit > 0 else len(to_process)

    for row in rows:
        artist = (row.get('Artist') or '').strip()
        song = (row.get('Song') or '').strip()
        album = (row.get('Album') or '').strip()
        fmt = (row.get('Format') or '').strip().upper()

        if is_placeholder_row(artist, song):
            removed_placeholders += 1
            continue

        if not clean_all and fmt in HIRES_FORMATS:
            cleaned_rows.append(row)
            continue

        if limit > 0 and checked_count >= limit:
            cleaned_rows.append(row)
            continue

        checked_count += 1
        print(f'\r[{checked_count}/{total_to_lookup}] Looking up: {artist[:25]} - {song[:35]:<35}', end='', flush=True)

        new_artist, new_song, new_album, matched = lookup_track_metadata(session, artist, song)
        cleaned_album = new_album if matched else (clean_text(album) or 'Unknown Album')

        if (new_artist, new_song, cleaned_album) != (artist, song, album):
            updated_count += 1
            if dry_run:
                print(f'\n  {artist} | {song} | {album}  -->  {new_artist} | {new_song} | {cleaned_album}')

        new_row = dict(row)
        new_row['Artist'] = new_artist or 'Unknown Artist'
        new_row['Song'] = new_song
        new_row['Album'] = cleaned_album
        cleaned_rows.append(new_row)
        time.sleep(0.25)

    print()

    # Deduplicate by normalized (Artist, Song), keeping higher quality
    deduped = {}
    for row in cleaned_rows:
        key = (normalize(row.get('Artist', '')), normalize(row.get('Song', '')))
        if not key[1]:
            continue
        if key not in deduped or quality_rank(row) > quality_rank(deduped[key]):
            deduped[key] = row

    final_rows = list(deduped.values())

    print(f'Placeholder rows removed: {removed_placeholders}')
    print(f'Rows updated:             {updated_count}')
    print(f'Final unique rows:        {len(final_rows)} (from {len(rows)})')

    if dry_run:
        print('[DRY RUN] No files modified.')
        return

    dest = Path(output_path) if output_path else src
    if not no_backup and dest.resolve() == src.resolve():
        backup_path = src.with_suffix('.csv.bak')
        shutil.copy2(src, backup_path)
        print(f'Backup saved to: {backup_path}')

    fieldnames = ['Artist', 'Song', 'Album', 'Format', 'Bitrate', 'Sample Rate']
    with open(dest, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(final_rows)
    print(f'Updated CSV written to: {dest}')


def parse_args():
    parser = argparse.ArgumentParser(description='Clean and enrich Artist/Album metadata in extracted_songs.csv via iTunes Search API.')
    parser.add_argument('--csv', default='extracted_songs.csv', help='Input CSV path (default: extracted_songs.csv)')
    parser.add_argument('--output', default=None, help='Output CSV path (default: overwrites input after saving .bak)')
    parser.add_argument('--limit', type=int, default=0, help='Optional max number of non-Hi-Res rows to look up')
    parser.add_argument('--all', action='store_true', help='Also look up/clean rows already marked as Hi-Res')
    parser.add_argument('--dry-run', action='store_true', help='Preview changes without modifying the CSV')
    parser.add_argument('--no-backup', action='store_true', help='Skip creating extracted_songs.csv.bak')
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    clean_csv_metadata(
        csv_path=args.csv,
        output_path=args.output,
        limit=args.limit,
        clean_all=args.all,
        dry_run=args.dry_run,
        no_backup=args.no_backup,
    )
