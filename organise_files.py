import argparse
import shutil
from pathlib import Path
import mutagen

from music_utils import clean_filename


def clean_name(text):
    return clean_filename(text, default='Unknown')


def organize_all_music(source_dir, dest_dir):
    source_path = Path(source_dir)
    dest_path = Path(dest_dir)

    files_moved = 0
    folders_skipped = 0

    print("Scanning directories...")

    # Walk through every folder in the source directory
    for folder in source_path.rglob('*'):
        if not folder.is_dir():
            continue

        # Find all audio files in this specific folder
        audio_files = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in [
            '.mp3', '.flac', '.m4a', '.wav', '.ogg']]

        # CONDITION: If the folder has 1 or 0 songs, leave it alone!
        if len(audio_files) <= 1:
            if len(audio_files) == 1:
                folders_skipped += 1
            continue

        # Process ALL audio files in the folders that have multiple songs
        for file_path in audio_files:
            try:
                # Read metadata to figure out where it belongs
                audio = mutagen.File(file_path, easy=True)
                if audio is None:
                    continue

                artist = clean_name(audio.get('artist', ['Unknown Artist'])[0])
                album = clean_name(audio.get('album', ['Unknown Album'])[0])
                title = clean_name(audio.get('title', [file_path.stem])[0])

                # Create the new organized folder structure: Dest / Artist / Album
                new_folder = dest_path / artist / album
                new_folder.mkdir(parents=True, exist_ok=True)

                # Create the new file name
                new_file_path = new_folder / \
                    f"{title}{file_path.suffix.lower()}"

                # Move the file
                if not new_file_path.exists():
                    shutil.move(str(file_path), str(new_file_path))
                    print(f"Moved: {title}  -->  {artist}/{album}/")
                    files_moved += 1

            except Exception as e:
                print(f"Error processing {file_path.name}: {e}")

    print("-" * 30)
    print("Organization Complete!")
    print(f"Files Moved: {files_moved}")
    print(f"Single/Alone Folders Skipped: {folders_skipped}")


def parse_args():
    parser = argparse.ArgumentParser(
        description='Organize multi-track music folders into Artist/Album/Title.<ext>.'
    )
    parser.add_argument(
        '--source',
        default=r'E:\phone_music\Music',
        help=r'Source directory to scan (default: E:\phone_music\Music)',
    )
    parser.add_argument(
        '--dest',
        default=r'D:\Music\Organised_music',
        help=r'Destination directory for organized files (default: D:\Music\Organised_music)',
    )
    return parser.parse_args()


if __name__ == '__main__':
    args = parse_args()
    organize_all_music(args.source, args.dest)
