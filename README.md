# Music_HiRes

Tools and scripts for organizing a local music collection, auditing audio quality/metadata into CSVs, and building a Hi-Res / FLAC music library (originally designed for a HiBy R1 DAP).

---

## Project Structure

```text
Music_HiRes/
├── app.py                       # Local web dashboard server (http://127.0.0.1:8080)
├── dashboard.html               # Interactive web UI with charts, live logs & track explorer
├── music_utils.py               # Shared normalization, quality ranking, and CSV/env helpers
├── organise_files.py            # Organizes multi-track folders into Artist/Album/Title.<ext>
├── music_csv.py                 # Scans music folders and exports deduplicated metadata/quality to CSV
├── clean_metadata.py            # Cleans noisy tags & fixes Artist/Album via iTunes Search API
├── slskd_downloader.py          # Primary: Automates Soulseek FLAC search & downloads via slskd API
├── hybrid_downloader.py         # Secondary: Downloads FLACs via Telegram Deezload with MP3 fallback
├── test_music_utils.py          # Unit tests for shared normalization, ranking, and CSV helpers
├── architecture.html            # Interactive architecture flowchart
├── Requirements.txt             # Python dependencies
├── HiRes_Music_Library_Plans.md # Initial architecture notes and Internet Archive reference plans
└── Songs/                       # Local directory containing downloaded .flac files (gitignored)
```

---

## Prerequisites

- **Python 3.9+** (recommended)
- **slskd** running locally (default `http://localhost:5030`) for `slskd_downloader.py` (primary Soulseek source)
- **Telegram API credentials** (only required if using `hybrid_downloader.py` as a secondary/fallback source):
  - Obtain `API_ID` and `API_HASH` from [my.telegram.org](https://my.telegram.org).

---

## Setup

1. **Clone or open the project folder:**
   ```powershell
   cd Music_HiRes
   ```

2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   *(On macOS/Linux: `source .venv/bin/activate`)*

3. **Install dependencies:**
   ```powershell
   pip install -r Requirements.txt
   ```

> **Note on `Requirements.txt`:** `internetarchive` and `yt-dlp` are included for planned/future download sources and are not yet used by the current scripts.

---

## Usage

### Web Dashboard (Recommended)

Start the local web control center and open `http://127.0.0.1:8080` in your browser:
```powershell
.\.venv\Scripts\python.exe app.py
```

Open [architecture.html](architecture.html) in any browser for an interactive visual flowchart of the pipeline.

### 1. Organize Existing Music (`organise_files.py`)

Moves audio files (`.mp3`, `.flac`, `.m4a`, `.wav`, `.ogg`) into a clean `Artist/Album/Title.<ext>` directory structure using embedded metadata tags.

- **Note:** Folders containing 0 or 1 audio file are intentionally skipped so standalone tracks aren't broken out of their folders.
- **Run with CLI arguments (or use built-in defaults):**
  ```powershell
  python organise_files.py --source "E:\phone_music\Music" --dest "D:\Music\Organised_music"
  ```

### 2. Audit Library Metadata & Quality (`music_csv.py`)

Recursively scans one or more folders (including all subfolders) of audio files and writes a deduplicated CSV containing `Artist`, `Song`, `Album`, `Format`, `Bitrate`, and `Sample Rate`. When the same song appears in multiple folders, it automatically keeps the highest-quality version (lossless `FLAC`/`WAV` over lossy, then higher sample rate/bitrate).

- **Scan `Songs/` (including all subfolders) and merge into `extracted_songs.csv`:**
  ```powershell
  python music_csv.py --dirs Songs --merge
  ```
- **Scan multiple folders from scratch:**
  ```powershell
  python music_csv.py --dirs Songs "D:\Music\Organised_music" --output extracted_songs.csv
  ```

### 3. Clean & Enrich Metadata (`clean_metadata.py`)

Cleans noisy tags (`www.*`, `[SouthMp3.Org]`, track number prefixes) and looks up canonical `Artist`, `Song`, and `Album` metadata via the iTunes Search API for non-Hi-Res rows in `extracted_songs.csv`.

- **Preview changes (`--dry-run`):**
  ```powershell
  python clean_metadata.py --dry-run --limit 10
  ```
- **Clean and update `extracted_songs.csv` (saves `extracted_songs.csv.bak` first):**
  ```powershell
  python clean_metadata.py
  ```

### 4. Upgrade Non-Hi-Res Tracks via Soulseek — Primary (`slskd_downloader.py`)

Reads `extracted_songs.csv` (gitignored), **skips** any track already in a lossless/Hi-Res format (`FLAC`, `WAV`, `ALAC`, `AIFF`, `DSD`, `DSF`, `DFF`), skips tracks already present in `--download-dir`, and skips tracks listed in `not_found_songs.csv`.

- **Configure:** Start `slskd` (default `http://localhost:5030`) and optionally add credentials to `.env` (ignored by Git):
  ```env
  SLSKD_URL=http://localhost:5030
  SLSKD_API_KEY=your_api_key
  # Or username/password:
  SLSKD_USERNAME=slskd
  SLSKD_PASSWORD=slskd
  ```
- **Preview before queuing (`--dry-run`):**
  ```powershell
  python slskd_downloader.py --dry-run --download-dir Songs
  ```
- **Search and queue lossless tracks (e.g., 50 tracks):**
  ```powershell
  python slskd_downloader.py --download-dir Songs --limit 50
  ```
- **Optional flags:**
  - `--allow-lossy`: Allow `MP3`/`M4A` if no lossless match is found.
  - `--retry-not-found`: Re-attempt tracks previously saved in `not_found_songs.csv`.
  - `--search-wait 12` / `--delay 2.0`: Tune peer search wait and delay between queries.
  - Activity is logged to `slskd_download_log.txt`, and missed tracks are merged into `not_found_songs.csv`.

### 5. Secondary / Fallback Downloader via Telegram Deezload (`hybrid_downloader.py`)

Fallback downloader for tracks not found on Soulseek. Reads `extracted_songs.csv` with the same Hi-Res/local/not-found skip logic.

- **Modes:**
  - `bot` *(default)*: Searches via `@DeezLoadApp` inline `.trk` queries, sends the best match to `@deezload2bot`, and downloads the audio reply with a live progress bar.
  - `channel`: Searches a Telegram channel/group for posted audio files matching `Artist` and `Song`, prioritizing `.flac` / `.wav`.
  - `legacy`: Runs the original `songs_list.csv` (`@deezload2bot` + NaaSongs scraping fallback) workflow.
- **Configure:** Add your Telegram credentials to `.env`:
  ```env
  TELEGRAM_API_ID=your_api_id
  TELEGRAM_API_HASH=your_api_hash
  ```
  *(In `@deezload2bot` on Telegram, set `/settings` quality to **FLAC** so lossless files are sent.)*
- **Preview before downloading (`--dry-run`):**
  ```powershell
  python hybrid_downloader.py --dry-run --download-dir Songs
  ```
- **Download a batch (e.g., 50 tracks):**
  ```powershell
  python hybrid_downloader.py --download-dir Songs --limit 50 --retry-not-found
  ```
  *(Note: In PowerShell, quote usernames starting with `@`, e.g. `--target "@deezload2bot"`.)*
- **Optional flags:**
  - `--retry-not-found`: Re-attempt tracks previously saved in `not_found_songs.csv`.
  - `--inline-bot "@DeezLoadApp"`: Override the inline search bot.
  - Activity is logged to `download_log.txt`, and missed tracks are merged into `not_found_songs.csv`.
  - On the first live run, Telethon will prompt you for your phone number and Telegram login code, creating a local `music_session.session` file.

---

## Testing

Run the unit tests for shared normalization, quality ranking, and CSV helpers:
```powershell
python -m unittest test_music_utils.py -v
```

---

## Roadmap / Planned Enhancements

See [HiRes_Music_Library_Plans.md](HiRes_Music_Library_Plans.md) for the initial Internet Archive FLAC lookup design. Potential next steps for this project include:

- CLI arguments (`argparse`) for `organise_files.py`
- Aligning `songs_list.csv` and `hybrid_downloader.py` legacy mode column handling
- Automated Internet Archive / `yt-dlp` fallback for tracks in `not_found_songs.csv`
