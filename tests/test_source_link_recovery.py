import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_site import reviewed_source_link


class SourceLinkRecoveryTests(unittest.TestCase):
    def test_only_same_host_full_page_with_exact_reviewed_body_is_promoted(self):
        original = 'https://example.org/en/article/notice'
        full = 'https://example.org/en/press-release/complete'
        source = {'article_id': 'article-1', 'url': original}
        reading = {'evidence_basis_summary': {'source_fingerprints': {'article-1': 'a' * 64}}}
        proof = {'article-1': {'discovery_url': original, 'url': full,
                               'body_sha256': 'a' * 64}}
        self.assertEqual(reviewed_source_link(source, reading, proof), full)
        self.assertEqual(reviewed_source_link(source, reading,
            {'article-1': {**proof['article-1'], 'body_sha256': 'b' * 64}}), original)
        self.assertEqual(reviewed_source_link(source, reading,
            {'article-1': {**proof['article-1'], 'url': 'https://other.org/full'}}), original)
        self.assertEqual(reviewed_source_link(source, reading,
            {'article-1': {**proof['article-1'], 'url': 'https://example.org/wp-json/post/1'}}), original)
        self.assertEqual(reviewed_source_link(source, reading,
            {'article-1': {**proof['article-1'], 'discovery_url': 'https://example.org/other'}}), original)


if __name__ == '__main__':
    unittest.main()
