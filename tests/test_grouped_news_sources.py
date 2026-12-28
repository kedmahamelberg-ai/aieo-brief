import unittest
from pathlib import Path

from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader


class GroupedNewsSources(unittest.TestCase):
    def test_multi_source_cards_link_every_publisher_once(self):
        env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[1] / 'templates'),
                          autoescape=True)
        card = env.get_template('components.html').make_module({'local': str}).card
        sources = [dict(publisher=name, url=f'https://example.org/{i}')
                   for i, name in enumerate(['First', 'Second & Co', 'Third'])]
        for complete in (True, False):
            for count in (1, 3):
                with self.subTest(complete=complete, count=count):
                    item = dict(kind='news', key='event:test', headline='Test', path='story/test/',
                                has_editorial=complete, sources=sources[:count], publisher='First')
                    html = BeautifulSoup(card(item), 'html.parser')
                    self.assertEqual(html.select_one('h2 a')['href'], item['path'])
                    links = html.select('[data-source-link]')
                    expected = [] if count == 1 and complete else item['sources']
                    self.assertEqual([link['href'] for link in links], [s['url'] for s in expected])
                    for link, source in zip(links, expected):
                        self.assertIn(source['publisher'], link.get_text())
