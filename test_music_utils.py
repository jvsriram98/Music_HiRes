"""Unit tests for shared music_utils helpers and CSV/ranking behavior."""

import tempfile
import unittest
from pathlib import Path

from music_utils import (
    clean_filename,
    clean_search_term,
    find_existing_lossless,
    is_hires_format,
    load_not_found_rows,
    normalize,
    parse_numeric,
    quality_rank,
    save_not_found_rows,
)


class TestMusicUtils(unittest.TestCase):
    def test_clean_filename(self):
        self.assertEqual(clean_filename('AC/DC: Back*In?Black'), 'ACDC BackInBlack')
        self.assertEqual(clean_filename('', default='Unknown'), 'Unknown')

    def test_clean_search_term(self):
        self.assertEqual(clean_search_term('01 - Song Name [SouthMp3.Org] (feat. Artist)'), 'Song Name')
        self.assertEqual(
            clean_search_term('02. Track (Live)', strip_release_tags=False),
            'Track (Live)',
        )
        self.assertEqual(clean_search_term('https://example.com Track Title'), 'Track Title')

    def test_normalize_and_parse_numeric(self):
        self.assertEqual(normalize('Daft Punk - Get Lucky!'), 'daftpunkgetlucky')
        self.assertEqual(parse_numeric('320 kbps'), 320)
        self.assertEqual(parse_numeric('44100 Hz'), 44100)
        self.assertEqual(parse_numeric(None), 0)

    def test_is_hires_and_quality_rank(self):
        self.assertTrue(is_hires_format('flac'))
        self.assertFalse(is_hires_format('mp3'))

        mp3 = {'Format': 'MP3', 'Sample Rate': '44100 Hz', 'Bitrate': '320 kbps'}
        flac_cd = {'Format': 'FLAC', 'Sample Rate': '44100 Hz', 'Bitrate': '900 kbps'}
        flac_hi = {'Format': 'FLAC', 'Sample Rate': '96000 Hz', 'Bitrate': '2800 kbps'}
        self.assertGreater(quality_rank(flac_cd), quality_rank(mp3))
        self.assertGreater(quality_rank(flac_hi), quality_rank(flac_cd))

    def test_find_existing_lossless(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / 'Daft Punk - Instant Crush.mp3').touch()
            self.assertIsNone(find_existing_lossless(root, 'Daft Punk', 'Instant Crush'))

            flac_path = root / 'Daft Punk - Instant Crush.flac'
            flac_path.touch()
            self.assertEqual(find_existing_lossless(root, 'Daft Punk', 'Instant Crush'), flac_path)
            self.assertEqual(
                find_existing_lossless(root, 'Daft Punk', 'Instant Crush (Live at Coachella)'),
                flac_path,
            )

    def test_not_found_rows_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / 'not_found.csv'
            initial = {}
            save_not_found_rows(
                csv_path,
                initial,
                [{'Artist': 'Artist A', 'Song': 'Song 1', 'Album': 'Alb', 'Format': 'MP3'}],
            )
            loaded = load_not_found_rows(csv_path)
            self.assertIn(('artista', 'song1'), loaded)

            save_not_found_rows(
                csv_path,
                loaded,
                [{'Artist': 'Artist B', 'Song': 'Song 2', 'Album': 'Alb2', 'Format': 'MP3'}],
            )
            loaded2 = load_not_found_rows(csv_path)
            self.assertEqual(len(loaded2), 2)


if __name__ == '__main__':
    unittest.main()
