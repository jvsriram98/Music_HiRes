import csv
import re
from pathlib import Path
import mutagen


def clean_string(text):
    if not text:
        return ""
    # Remove special characters that break file paths
    text = re.sub(r'[\\/*?:"<>|]', "", str(text))
    return text.strip()


def extract_metadata(directory_path, output_csv):
    songs_data = []
    seen = set()

    # Check all files in the directory
    for file_path in Path(directory_path).rglob('*'):
        # Only process audio files we care about
        if file_path.suffix.lower() not in ['.mp3', '.flac', '.m4a', '.wav', '.ogg']:
            continue

        try:
            # mutagen.File automatically figures out the file format
            audio = mutagen.File(file_path, easy=True)

            if audio is None:
                continue

            # 1. Get Audio Quality & Format
            bitrate = int(audio.info.bitrate / 1000) if hasattr(audio,
                                                                'info') and hasattr(audio.info, 'bitrate') else 0
            sample_rate = audio.info.sample_rate if hasattr(
                audio, 'info') and hasattr(audio.info, 'sample_rate') else 0

            # Clean up the extension to use as the format label (e.g., ".flac" -> "FLAC")
            file_format = file_path.suffix.lower().replace('.', '').upper()

            # 2. Get Text Metadata (Artist, Song, Album)
            artist = clean_string(audio.get('artist', ['Unknown Artist'])[0])
            title = clean_string(audio.get('title', [file_path.stem])[0])
            album = clean_string(audio.get('album', ['Unknown Album'])[0])

            # 3. Save to our list
            if title and (artist, title) not in seen:
                # Inserted file_format right before Bitrate
                songs_data.append(
                    [artist, title, album, file_format, f"{bitrate} kbps", f"{sample_rate} Hz"])
                seen.add((artist, title))

        except Exception as e:
            print(f"Skipping {file_path.name} due to error: {e}")

    # Build the CSV
    with open(output_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        # Added 'Format' to the headers
        writer.writerow(['Artist', 'Song', 'Album',
                        'Format', 'Bitrate', 'Sample Rate'])
        writer.writerows(songs_data)

    print(f"Extraction complete. Found {len(songs_data)} unique audio files.")


# CHANGE THIS PATH to where your MP3s are actually located
# extract_metadata(r'E:\phone_music\Music', 'extracted_songs.csv')
extract_metadata(r'D:\Music\Organised_music', 'extracted_songs.csv')
# extract_metadata(r'D:\Music\Linkin Park [Hybrid Theory]', 'new_songs.csv')
