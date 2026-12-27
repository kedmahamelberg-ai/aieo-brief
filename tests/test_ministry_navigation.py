import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from source_evidence_quality import assess_body


class MinistryFooter(unittest.TestCase):
    def test_directory_is_not_reporting(self):
        menu = '相关链接：\n\n- 中央部委\n中国政府网\n' + '教育部\n' * 40 + '重要链接\n- 干部考录'
        self.assertIn('ministry_navigation_only', assess_body({'body_text': menu})['flags'])
        actual = 'The council appointed its first secretary-general by consensus, according to the spokesman. ' * 4
        self.assertTrue(assess_body({'body_text': actual + menu})['usable_complete_body'])

    def test_complete_exchange_only(self):
        import hashlib
        from source_supplements import verified_text
        from types import SimpleNamespace
        parts = ['报社记者：陈杰为何获人工智能合作组织任命？', '发言人：理事会任命。', '成员达成共识。']
        digest = hashlib.sha256('\n'.join(parts).encode()).hexdigest()
        def fetch(url, timeout):
            html = '<div id="News_Body_Txt_A">' + ''.join('<p>'+p+'</p>' for p in parts + ['另一记者：新问题']) + '</div>'
            return SimpleNamespace(content=html.encode(), raise_for_status=lambda: None)
        source = dict(source_url='https://www.mfa.gov.cn/example', evidence_sha256=digest)
        self.assertEqual(verified_text(source, fetch), '\n'.join(parts))
        parts.pop()
        self.assertEqual(verified_text(source, fetch), '')
