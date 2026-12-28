import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from source_supplements import reviewed_un_intro
from source_evidence_quality import assess_body


class ReviewedLead(unittest.TestCase):
    def setUp(self):
        self.body = '这是用于检查正文和标题是否相符的测试段落。' * 40
        self.original = '标题\n\n' + self.body
        self.url = 'https://news.un.org/zh/story/2026/12/1234567'
        self.record = [dict(article_id='example', publisher='UN News', headline='Test', url=self.url)]
        self.hashes = {'example': hashlib.sha256(self.original.encode()).hexdigest()}
        self.sources = [dict(source_url=self.url, evidence=self.original,
                             quality=assess_body(dict(body_text=self.original)))]
        self.full = '标题\n\n测试 导语\n\n' + self.body
        self.seed = dict(reviewed_un_intro=dict(source_url=self.url,
                         original_sha256=hashlib.sha256(self.original.encode()).hexdigest()),
                         evidence_sha256=[hashlib.sha256(self.full.encode()).hexdigest()])
        self.html = f"""<main id="content"><h1>标题</h1>
          <div id="block-views-block-content-fields-block-lead">
          <p class="views-field-field-news-story-lead">测试 <a>导语</a></p></div>
          <div id="block-views-block-content-fields-block-body"><p>{self.body}</p></div>
          <aside class="views-field-field-news-story-lead">别的新闻</aside></main>"""

    def run_page(self, html, status=200):
        get = Mock(return_value=Mock(status_code=status, content=html.encode()))
        return reviewed_un_intro(self.sources, self.seed, self.record, self.hashes, get)

    def test_exact_primary_lead_only(self):
        result = self.run_page(self.html)
        self.assertEqual(result[0]['evidence'], self.full)
        self.assertEqual(result[0]['quality']['body_sha256'], self.seed['evidence_sha256'][0])
        self.assertEqual(self.sources[0]['evidence'], self.original)

    def test_unavailable_private_snapshot_still_requires_both_digests(self):
        get = Mock(return_value=Mock(status_code=200, content=self.html.encode()))
        result = reviewed_un_intro([], self.seed, self.record, self.hashes, get)
        self.assertEqual(result[0]['evidence'], self.full)
        self.assertEqual(result[0]['source_url'], self.url)
        self.assertFalse(reviewed_un_intro([], self.seed, self.record, {}, get))
        self.assertFalse(reviewed_un_intro([], self.seed, self.record * 2, self.hashes, get))
        get.assert_called_once()

    def test_fail_closed(self):
        for html in (self.html * 2, self.html.replace('标题', '不同'),
                     self.html.replace(self.body, '内容'), self.html.replace('测试 ', '改动 ')):
            self.assertIs(self.run_page(html), self.sources)
        self.assertIs(self.run_page(self.html, 302), self.sources)
        get = Mock(side_effect=requests.Timeout())
        self.assertIs(reviewed_un_intro(self.sources, self.seed, self.record, self.hashes, get), self.sources)

    def test_no_fetch_for_unmatched_identity(self):
        get = Mock()
        for sources in (self.sources * 2, [dict(self.sources[0], source_url=self.url+'1')],
                        [dict(self.sources[0], quality={'body_sha256': 'changed'})]):
            self.assertIs(reviewed_un_intro(sources, self.seed, self.record, self.hashes, get), sources)
        get.assert_not_called()
