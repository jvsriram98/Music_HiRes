"""Shared constants and utility helpers for the Music_HiRes pipeline."""

import csv
import os
import re
from pathlib import Path

HIRES_FORMATS = {'FLAC', 'WAV', 'ALAC', 'AIFF', 'DSD', 'DSF', 'DFF'}
LOSSLESS_EXTENSIONS = {'.flac', '.wav', '.alac', '.aiff', '.dsf', '.dff'}
AUDIO_EXTENSIONS = {'.mp3', '.flac', '.m4a', '.wav', '.ogg', '.alac', '.aiff', '.dsf', '.dff'}
CSV_FIELDNAMES = ['Artist', 'Song', 'Album', 'Format', 'Bitrate', 'Sample Rate', 'Status']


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


def clean_filename(text, default=''):
    """Strip characters that are invalid in file/directory names."""
    if not text:
        return default
    cleaned = re.sub(r'[\\/*?:"<>|]', '', str(text)).strip()
    return cleaned or default


def clean_search_term(text, strip_release_tags=True):
    """Strip website tags, track numbers, and noisy suffixes before searching."""
    if not text:
        return ''
    cleaned = str(text)
    cleaned = re.sub(r'https?://\S+|www\.\S+|http[a-z0-9.-]+\.[a-z]{2,}\S*', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'\[[^\]]*\]', '', cleaned)
    if strip_release_tags:
        cleaned = re.sub(
            r'\((?:feat\.?|ft\.?|original mix|remix|radio edit|explicit|clean)[^)]*\)',
            '',
            cleaned,
            flags=re.IGNORECASE,
        )
    cleaned = re.sub(r'\b\S+\.(com|pk|org|net|in|co|ru|eu|to)\b', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r'^\d{1,3}\s*[-._]\s*', '', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip(' -_')


def normalize(text):
    """Lowercase alphanumeric-only normalization for fuzzy matching."""
    return re.sub(r'[^a-z0-9]+', '', str(text or '').lower())


def parse_numeric(value):
    """Extract the first integer from a string (e.g., '320 kbps' -> 320)."""
    match = re.search(r'\d+', str(value or ''))
    return int(match.group()) if match else 0


def is_hires_format(fmt):
    """Return True if the format string represents a lossless/Hi-Res format."""
    return str(fmt or '').strip().upper() in HIRES_FORMATS


def quality_rank(row):
    """Return a comparable tuple so lossless / higher sample rate / higher bitrate wins."""
    fmt = str(row.get('Format', '')).strip().upper()
    return (
        1 if fmt in HIRES_FORMATS else 0,
        parse_numeric(row.get('Sample Rate', 0)),
        parse_numeric(row.get('Bitrate', 0)),
    )


def render_progress(current, total, width=28, detail=''):
    """Print an in-place terminal progress bar without external dependencies."""
    if total <= 0:
        return
    ratio = min(1.0, current / total)
    filled = int(width * ratio)
    bar = '#' * filled + '-' * (width - filled)
    pct = int(ratio * 100)
    short_detail = (detail[:32] + '...') if len(detail) > 35 else detail
    line = f'\r[{bar}] {pct:3d}% ({current}/{total}) {short_detail}'
    print(line.ljust(95), end='', flush=True)


def index_existing_lossless(download_dir):
    """Pre-scan download_dir once and return [(normalized_stem, Path), ...] for lossless files."""
    root = Path(download_dir)
    if not root.exists():
        return []
    indexed = []
    for path in root.rglob('*'):
        if path.is_file() and path.suffix.lower() in LOSSLESS_EXTENSIONS:
            indexed.append((normalize(path.stem), path))
    return indexed


def has_indexed_lossless(lossless_index, artist, song):
    """Return matching Path from a pre-built lossless index, or None."""
    cleaned_song = clean_search_term(song)
    base_song = re.sub(r'\([^)]*\)', '', cleaned_song).strip(' -_')
    norm_song = normalize(cleaned_song) or normalize(song)
    norm_base_song = normalize(base_song)
    norm_artist = normalize(clean_search_term(artist))
    if norm_artist.isdigit():
        norm_artist = ''
    if not norm_song:
        return None

    song_candidates = [norm_song]
    if norm_base_song and norm_base_song != norm_song and len(norm_base_song) >= 4:
        song_candidates.append(norm_base_song)

    for norm_name, path in lossless_index:
        for candidate in song_candidates:
            if candidate in norm_name and (not norm_artist or norm_artist in norm_name or norm_name.startswith(candidate)):
                return path
    return None


def find_existing_lossless(download_dir, artist, song):
    """Check if a lossless file for this artist/song already exists in download_dir."""
    return has_indexed_lossless(index_existing_lossless(download_dir), artist, song)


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
    """Merge and save not-found tracks without overwriting prior entries."""
    merged = dict(existing_rows)
    for row in new_rows:
        key = (normalize(row.get('Artist', '')), normalize(row.get('Song', '')))
        if key[1]:
            merged[key] = row
    with open(not_found_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['Artist', 'Song', 'Album', 'Format'])
        writer.writeheader()
        writer.writerows(merged.values())


def sync_extracted_csv_statuses(csv_path, status_by_key):
    """Update the Status column in extracted_songs.csv using a (norm_artist, norm_song) -> status map."""
    path = Path(csv_path)
    if not path.exists():
        return
    with open(path, 'r', encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))

    updated_rows = []
    for row in rows:
        artist = (row.get('Artist') or '').strip()
        song = (row.get('Song') or '').strip()
        if not song:
            continue
        key = (normalize(artist), normalize(song))
        default_status = 'Hi-Res' if is_hires_format(row.get('Format', '')) else 'Pending'
        row['Status'] = status_by_key.get(key) or row.get('Status') or default_status
        updated_rows.append(row)

    with open(path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(updated_rows)
