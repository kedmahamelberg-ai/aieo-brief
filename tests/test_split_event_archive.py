import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from split_event_archive import restore_split_archives


class SplitEventArchive(unittest.TestCase):
    def test_restores_only_after_the_corrected_source_identity_is_current(self):
        original={'key':'event:old','kind':'news','edition':'2026-W49',
                  'has_editorial':True,'what_happened':'Earlier checked occurrence',
                  'body_paragraphs':['Earlier accepted body.'],
                  'sources':[{'url':'https://example.org/old'}]}
        overwritten={**original,'edition':'2026-W50','what_happened':'Different occurrence'}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'data/editorial/split-event-archive-restorations.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'schema_version':'brief_split_event_archive_restorations_v1',
              'restorations':[{'corrected_release_id':'2026-W50','separate_event_id':'new',
                'original_source_urls':['https://example.org/old'],'reason':'Source identity split',
                'article':original}]}))
            self.assertEqual(restore_split_archives([overwritten],{'event:old'},'2026-W50',root),[overwritten])
            self.assertEqual(restore_split_archives([overwritten],{'event:new'},'2026-W50',root),[original])
            self.assertEqual(restore_split_archives([original],{'event:new'},'2026-W50',root),[original])
            reviewed={**overwritten,'human_reviewed':True}
            self.assertEqual(restore_split_archives([reviewed],{'event:new'},'2026-W50',root),[reviewed])


if __name__=='__main__':unittest.main()
