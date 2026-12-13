import contextlib
import io
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import verify_live_news_coverage as coverage


class NewsPublicationPropagation(unittest.TestCase):
    def test_waits_beyond_the_old_twenty_second_window_for_a_verified_site(self):
        report={'observatory_developments':73,'brief_records':73,
                'rendered_news_cards':148,'full_brief_articles':73,
                'live_article_routes_verified':148}
        with patch.object(coverage,'verified_live_report',side_effect=[
                ValueError('stale 66-article edge'),ValueError('stale edge'),
                ValueError('stale article route'),report]) as check, \
             patch.object(coverage.time,'monotonic',return_value=0), \
             patch.object(coverage.time,'sleep') as sleep, \
             patch.dict(coverage.os.environ,{},clear=True), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            coverage.main()
        self.assertEqual(check.call_count,4)
        self.assertEqual([call.args[0] for call in sleep.call_args_list],[45,45,45])
        self.assertIn('"full_brief_articles": 73',output.getvalue())
        self.assertNotIn('::error::',output.getvalue())

    def test_persistent_missing_article_still_fails_after_the_bound(self):
        with patch.object(coverage,'verified_live_report',side_effect=ValueError(
                '1 source-ready development still lacks a completed Brief article')), \
             patch.object(coverage.time,'monotonic',side_effect=[0,661]), \
             patch.object(coverage.time,'sleep') as sleep, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as failure:
                coverage.main()
        self.assertEqual(failure.exception.code,1)
        sleep.assert_not_called()
        self.assertIn('::error::Live Observatory',output.getvalue())


if __name__=='__main__':unittest.main()
