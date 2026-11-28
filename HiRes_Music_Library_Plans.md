# HiRes Music Library Setup Plans

Building a FLAC/Hi-Res music library for HiBy R1 from existing MP3 collection via Internet Archive

---

## Plan 1: Extract Artist & Song Names from MP3 Library

```text
PLAN: MP3_LIBRARY_EXTRACTOR

INPUT: Path to local MP3 folder
OUTPUT: CSV file (artist, song, album)

PROCESS:

1. SCAN_DIRECTORY
   - Find all MP3 files recursively in the given folder
   - Store full file paths in a list

2. READ_METADATA
   FOR EACH mp3_file in file_list:
     a. Read ID3 tags (v1, v2.3, v2.4 - try all versions)
     b. Extract:
        - Artist name (ID3 tag: TPE1 or Artist field)
        - Song/Track name (ID3 tag: TIT2 or Title field)
        - Album name (Crucial for Internet Archive context)
     c. Handle missing tags:
        - If no ID3 tags found → use file name as fallback
        - If artist missing → mark as "Unknown Artist"
        - If song missing → use filename as song name

3. CLEAN_DATA
   FOR EACH extracted entry:
     a. Trim whitespace from artist and song names
     b. Remove special characters that break file paths (/, \, :, etc.)
     c. Normalize case if needed (optional: lowercase or Title Case)
     d. Check for duplicates → keep only first occurrence
     e. Skip entries with empty artist OR empty song name

4. BUILD_CSV
   - Create header row: [Artist, Song, Album]
   - FOR EACH cleaned entry:
     - Write row: [artist_name, song_name, album_name]
   - Save as 'extracted_songs.csv'

EDGE_CASES:
- Corrupted MP3 files → skip with error log
- Multiple artists in one song → use first artist (or strip "feat.")
- Very long file names → truncate intelligently
- Non-ASCII characters → handle encoding properly
```

### Python Implementation for Plan 1

*Prerequisites: Install the mutagen library via `pip install mutagen`*

```python
import csv
import re
from pathlib import Path
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3NoHeaderError

def clean_string(text):
    if not text: return ""
    # Remove special characters that break file paths
    text = re.sub(r'[\\/*?:"<>|]', "", text)
    return text.strip()

def extract_metadata(directory_path, output_csv):
    songs_data = []
    seen = set()

    # Recursively find all MP3 files
    for file_path in Path(directory_path).rglob('*.mp3'):
        try:
            tags = EasyID3(file_path)
            # Take the first item in the list if the tag exists
            artist = clean_string(tags.get('artist', [''])[0])
            title = clean_string(tags.get('title', [''])[0])
            album = clean_string(tags.get('album', [''])[0])
        except ID3NoHeaderError:
            artist = "Unknown Artist"
            title = clean_string(file_path.stem)
            album = "Unknown Album"

        if title and (artist, title) not in seen:
            songs_data.append([artist, title, album])
            seen.add((artist, title))

    # Build the CSV
    with open(output_csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['Artist', 'Song', 'Album'])
        writer.writerows(songs_data)

    print(f"Extraction complete. Found {len(songs_data)} unique songs.")

# Usage Example:
# extract_metadata('./my_mp3_library', 'extracted_songs.csv')
```

---

## Plan 2: Download Hi-Res FLAC from Internet Archive

```text
PLAN: INTERNET_ARCHIVE_FLAC_DOWNLOADER

INPUT: CSV file (Artist, Song, Album)
OUTPUT: Organized FLAC files in folder structure

PROCESS:

1. LOAD_CSV
   - Read CSV file
   - Validate columns exist: Artist, Song, Album
   - Skip empty rows or rows with missing data

2. SEARCH_LOOP
   FOR EACH row in CSV:
     a. Extract: artist_name, song_name, album_name
     b. Format search query targeting IA "Items" (usually entire albums)
     c. Send query to Internet Archive API
     d. Handle no results → log as "NOT_FOUND" and continue

3. FILTER_RESULTS & LOCATE TRACKS
   FOR EACH matched Item in search results:
     a. Fetch the list of internal files for that Item
     b. Verify a FLAC file exists that matches the song_name
     c. If multiple FLAC files → pick first/best match
     d. If no valid FLAC in item → mark as "NO_FLAC_AVAILABLE"

4. ORGANIZE_STRUCTURE & DOWNLOAD
   FOR EACH located FLAC file:
     a. Create folder structure: /FLAC_Downloads/Artist_Name/
     b. Check if Song_Name.flac already exists locally (skip if yes)
     c. Start download using IA streaming API
     d. Show progress indicator (%, size)
     e. On error: Log error, skip file, continue

5. LOGGING
   FOR EACH song processed:
     - Log status: SUCCESS, NOT_FOUND, NO_FLAC, ALREADY_EXISTS
```

### Python Implementation for Plan 2

*Prerequisites: Install the official library via `pip install internetarchive`*

```python
import csv
import logging
from pathlib import Path
from internetarchive import search_items, get_item

# Set up logging for NOT_FOUND or ERRORS
logging.basicConfig(filename='download_log.txt', level=logging.INFO)

def clean_filename(text):
    import re
    return re.sub(r'[\\/*?:"<>|]', "", text).strip()

def download_flac_from_ia(csv_path, output_dir):
    output_base = Path(output_dir)
    output_base.mkdir(exist_ok=True)

    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)

        for row in reader:
            artist = row['Artist']
            song = row['Song']

            print(f"Searching for: {artist} - {song}")

            # Query IA for items containing the artist and FLAC format
            query = f'creator:("{artist}") AND title:("{song}") AND format:(Flac)'
            search_results = search_items(query)

            found_file = False
            for result in search_results:
                # Retrieve the specific item/album matching the query
                item = get_item(result['identifier'])

                # Iterate through files inside the item to find the specific track
                for file in item.files:
                    if file['format'] == 'Flac' and song.lower() in file['name'].lower():
                        artist_dir = output_base / clean_filename(artist)
                        artist_dir.mkdir(exist_ok=True)

                        dest_path = artist_dir / f"{clean_filename(song)}.flac"

                        if not dest_path.exists():
                            print(f"Downloading to {dest_path}...")
                            try:
                                # The IA library handles streaming and rate limiting
                                item.download(file['name'], dest_dir=str(artist_dir))
                                found_file = True
                            except Exception as e:
                                logging.error(f"DOWNLOAD_FAILED: {artist} - {song} | Error: {e}")
                        else:
                            print(f"ALREADY_EXISTS: {dest_path}")
                            found_file = True

                        break # Move to next song once downloaded or skipped

                if found_file:
                    break # Stop checking other items if we found the track

            if not found_file:
                logging.info(f"NOT_FOUND: {artist} - {song}")
                print(f"Not found or no FLAC available for: {song}")

# Usage Example:
# download_flac_from_ia('extracted_songs.csv', './flac_downloads')
```

---

## File Structure After Completion

```text
/flac_downloads/
├── Pink Floyd/
│   ├── Comfortably Numb.flac
│   └── Wish You Were Here.flac
├── The Beatles/
│   ├── Hey Jude.flac
│   └── Let It Be.flac
└── [Artist Name]/
    └── [Song Name].flac
```

Then transfer entire `flac_downloads/` folder to microSD card for HiBy R1.
