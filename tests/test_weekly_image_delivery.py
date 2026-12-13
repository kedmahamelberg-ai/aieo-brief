import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_site import pin_weekly_images, prune_unreferenced_culture_photos


class WeeklyImageDelivery(unittest.TestCase):
    def test_archived_art_survives_daily_culture_rotation_at_a_fresh_url(self):
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            relative = 'assets/culture/' + 'a' * 24 + '.jpg'
            source = site / relative
            source.parent.mkdir(parents=True)
            Image.new('RGB', (12, 16), 'red').save(source)
            original = source.read_bytes()
            archived = {'markets': {'status': 'ready', 'image_path': relative}}
            prune_unreferenced_culture_photos(site, [], [archived])
            paths = pin_weekly_images(site, [archived])
            target = site / paths[relative]
            self.assertNotEqual(paths[relative], relative)
            self.assertIn(hashlib.sha256(original).hexdigest()[:16], paths[relative])
            source.unlink()  # A later culture cleanup cannot remove weekly art.
            self.assertEqual(target.read_bytes(), original)
            with Image.open(target) as image:
                image.load()
                self.assertEqual(image.size, (12, 16))
            self.assertEqual(archived['markets']['image_path'], relative)

    def test_missing_or_corrupt_ready_image_blocks_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder)
            section = {'markets': {'status': 'ready', 'image_path': 'assets/missing.jpg'}}
            with self.assertRaisesRegex(ValueError, 'missing from deployment'):
                pin_weekly_images(site, [section])
            corrupt = site / 'assets/missing.jpg'
            corrupt.parent.mkdir(parents=True)
            corrupt.write_text('not a photograph')
            with self.assertRaises(OSError):
                pin_weekly_images(site, [section])


if __name__ == '__main__':
    unittest.main()
