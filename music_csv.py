import argparse
import csv
import re
from pathlib import Path
import mutagen

AUDIO_EXTENSIONS = {'.mp3', '.flac', '.m4a', '.wav', '.ogg', '.alac', '.aiff', '.dsf', '.dff'}
LOSSLESS_FORMATS = {'FLAC', 'WAV', 'ALAC', 'AIFF', 'DSF', 'DFF'}


def clean_string(text):
    if not text:
        return ''
    # Remove special characters that break file paths
    text = re.sub(r'[\\/*?:"<>|]', '', str(text))
    return text.strip()


def parse_numeric(value):
    match = re.search(r'\d+', str(value or ''))
    return int(match.group()) if match else 0


def quality_rank(row):
    """Return a comparable tuple so lossless / higher sample rate / higher bitrate wins."""
    fmt = str(row.get('Format', '')).strip().upper()
    is_lossless = 1 if fmt in LOSSLESS_FORMATS else 0
    sample_rate = parse_numeric(row.get('Sample Rate', 0))
    bitrate = parse_numeric(row.get('Bitrate', 0))
    return (is_lossless, sample_rate, bitrate)


def normalize_key(artist, song):
    """Normalize (artist, song) ignoring feat./parentheticals/punctuation so merges upgrade MP3 rows."""
    base_artist = re.split(r'\s+(?:feat\.?|ft\.?|featuring|vs\.?)\s+|[,&/]', str(artist or ''), maxsplit=1, flags=re.IGNORECASE)[0]
    base_song = re.sub(r'\([^)]*\)|\[[^\]]*\]', '', str(song or ''))
    norm_artist = re.sub(r'[^a-z0-9]+', '', base_artist.lower())
    norm_song = re.sub(r'[^a-z0-9]+', '', base_song.lower())
    return (norm_artist, norm_song)


def read_existing_csv(csv_path):
    """Load existing rows from extracted_songs.csv if --merge is used."""
    records = {}
    path = Path(csv_path)
    if not path.exists():
        return records

    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            artist = clean_string(row.get('Artist', ''))
            song = clean_string(row.get('Song', ''))
            if not song:
                continue
            key = normalize_key(artist, song)
            entry = {
                'Artist': artist or 'Unknown Artist',
                'Song': song,
                'Album': clean_string(row.get('Album', '')) or 'Unknown Album',
                'Format': str(row.get('Format', '')).strip().upper(),
                'Bitrate': str(row.get('Bitrate', '0 kbps')).strip(),
                'Sample Rate': str(row.get('Sample Rate', '0 Hz')).strip(),
            }
            if key not in records or quality_rank(entry) > quality_rank(records[key]):
                records[key] = entry
    return records


def extract_metadata(directory_paths, output_csv, merge=False):
    records = read_existing_csv(output_csv) if merge else {}
    initial_count = len(records)
    scanned_files = 0
    upgraded = 0

    for directory_path in directory_paths:
        root = Path(directory_path)
        if not root.exists():
            print(f'Warning: Directory not found, skipping: {root}')
            continue

        print(f'Scanning recursively: {root}')
        for file_path in root.rglob('*'):
            if not file_path.is_file() or file_path.suffix.lower() not in AUDIO_EXTENSIONS:
                continue

            scanned_files += 1
            try:
                audio = mutagen.File(file_path, easy=True)
                if audio is None:
                    continue

                bitrate = (
                    int(audio.info.bitrate / 1000)
                    if hasattr(audio, 'info') and hasattr(audio.info, 'bitrate') and audio.info.bitrate
                    else 0
                )
                sample_rate = (
                    audio.info.sample_rate
                    if hasattr(audio, 'info') and hasattr(audio.info, 'sample_rate') and audio.info.sample_rate
                    else 0
                )
                file_format = file_path.suffix.lower().replace('.', '').upper()

                artist = clean_string(audio.get('artist', ['Unknown Artist'])[0]) or 'Unknown Artist'
                title = clean_string(audio.get('title', [file_path.stem])[0]) or clean_string(file_path.stem)
                album = clean_string(audio.get('album', ['Unknown Album'])[0]) or 'Unknown Album'

                if not title:
                    continue

                entry = {
                    'Artist': artist,
                    'Song': title,
                    'Album': album,
                    'Format': file_format,
                    'Bitrate': f'{bitrate} kbps',
                    'Sample Rate': f'{sample_rate} Hz',
                }

                key = normalize_key(artist, title)
                if key not in records:
                    records[key] = entry
                elif quality_rank(entry) > quality_rank(records[key]):
                    records[key] = entry
                    upgraded += 1

            except Exception as e:
                print(f'Skipping {file_path.name} due to error: {e}')

    rows = list(records.values())
    with open(output_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['Artist', 'Song', 'Album', 'Format', 'Bitrate', 'Sample Rate'])
        writer.writeheader()
        writer.writerows(rows)

    print(f'Extraction complete. Scanned {scanned_files} audio files.')
    print(f'Total unique songs in {output_csv}: {len(rows)}')
    if merge:
        print(f'New songs added: {len(rows) - initial_count} | Existing songs upgraded in quality: {upgraded}')


def parse_args():
    parser = argparse.ArgumentParser(
        description='Recursively scan one or more music folders and export metadata to CSV.'
    )
    parser.add_argument(
        '--dirs',
        nargs='+',
        default=['Songs'],
        help='One or more root folders to scan recursively (default: Songs)',
    )
    parser.add_argument(
        '--output',
        default='extracted_songs.csv',
        help='Output CSV path (default: extracted_songs.csv)',
    )
    parser.add_argument(
        '--merge',
        action='store_true',
        help='Merge into existing output CSV, upgrading entries if a higher-quality file is found',
    )
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    extract_metadata(args.dirs, args.output, merge=args.merge)
