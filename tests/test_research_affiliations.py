import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from research_affiliations import clean_institutions, _arxiv_institutions, numbered_pdf_affiliations, apply_reviewed_affiliations


class AffiliationNotes(unittest.TestCase):
    def test_internship_note_is_not_an_affiliation(self):
        names = ['Carnegie Mellon University', 'NVIDIA', 'Work done during internship at NVIDIA']
        self.assertEqual(clean_institutions(names), names[:2])

    def test_navigation_notes_and_list_of_authors(self):
        self.assertEqual(clean_institutions(["LG InnotekProject PageCode",
            "University of Singapore*Equal contribution",
            "University of Singapore", "First Author, Second Author",
            "University of Linz (Work done during an internship at Apple Inc.)"],
            ["First Author", "Second Author"]), ["LG Innotek", "University of Singapore", "University of Linz"])

    def test_latex_addr_marker_does_not_duplicate_institution(self):
        self.assertEqual(clean_institutions(['\\addr Yale University', 'Yale University']),
                         ['Yale University'])

    def test_full_numbered_affiliations_without_truncation(self):
        names = ["Institution " + chr(65+i) for i in range(26)]
        section = "AFFILIATIONS\n" + "".join(f"{i}. {name}\n" for i,name in enumerate(names,1))
        self.assertEqual(numbered_pdf_affiliations(section),names)
        self.assertEqual(numbered_pdf_affiliations("Title\n1KAIST 2LG Innotek\nAbstract"),
                         ["KAIST","LG Innotek"])

    def test_reviewed_empty_byline_and_version_scope(self):
        paper={"key":"paper:d8f173e9801701cf178ae475","arxiv_id":"2611.34934v1",
               "pdf_url":"https://arxiv.org/pdf/2611.34934v1","institutions":["Author Name"]}
        self.assertTrue(apply_reviewed_affiliations(paper))
        self.assertEqual(paper["institutions"],[])
        paper["arxiv_id"]="2611.34934v2"
        self.assertFalse(apply_reviewed_affiliations(paper))

    def test_verified_omniact_author_name_is_version_bound(self):
        paper = {"key": "paper:2a78e0ce0652706d8cd7a69c",
                 "arxiv_id": "2611.33158v1",
                 "pdf_url": "https://arxiv.org/pdf/2611.33158v1",
                 "authors": ["Jason Ren"], "institutions": []}
        self.assertTrue(apply_reviewed_affiliations(paper))
        self.assertIn("Zhongzheng Ren", paper["authors"])
        self.assertNotIn("Jason Ren", paper["authors"])
        paper["arxiv_id"] = "2611.33158v2"
        self.assertFalse(apply_reviewed_affiliations(paper))

    def test_postal_address_is_not_an_institution(self):
        self.assertEqual(clean_institutions([
            'Learning & Generation Lab, The Hong Kong Polytechnic University',
            'Hung Hom, Kowloon, Hong Kong']),
            ['Learning & Generation Lab, The Hong Kong Polytechnic University'])

    def test_numbered_company_affiliations_are_preserved(self):
        markup = ('<div class="ltx_authors">Author Name'
                  '<span class="ltx_role_affiliation"><sup>1</sup>NAVER Cloud,'
                  '<sup>2</sup>Korea Advanced Institute of Science and Technology</span></div>')
        with patch('research_affiliations.requests.get') as get:
            get.return_value.text = markup
            names, _ = _arxiv_institutions({'arxiv_id':'2611.31237v1', 'authors':['Author Name']})
        self.assertEqual(names, ['NAVER Cloud', 'Korea Advanced Institute of Science and Technology'])

    def test_unmarked_numbered_author_block_keeps_company(self):
        markup = '<div class="ltx_authors"><span>Author Name</span><sup>1</sup><br><sup>1</sup><span>Canva</span></div>'
        with patch('research_affiliations.requests.get') as get:
            get.return_value.text = markup
            names, _ = _arxiv_institutions({'arxiv_id':'2611.33151v1', 'authors':['Author Name']})
        self.assertEqual(names, ['Canva'])
    def test_arxiv_location_and_department_cells_are_not_institutions(self):
        self.assertEqual(clean_institutions(['Department of Mathematics',
                                             'Technical University of Munich', 'Garching, Germany',
                                             'Munich Re', 'San Francisco, USA']),
                         ['Technical University of Munich', 'Munich Re'])
        self.assertEqual(clean_institutions([
            'Department of Industrial and Systems Engineering, University of Minnesota, USA (']),
            ['University of Minnesota'])
    def test_equal_contribution_is_not_an_institution(self):
        values = ['Carnegie Mellon University', '*Equal contribution', '∗Equal contribution',
                  'Carnegie Mellon University, *Equal contribution',
                  'Carnegie Mellon University ∗Equal contribution']
        self.assertEqual(clean_institutions(values), ['Carnegie Mellon University'])


if __name__ == '__main__':
    unittest.main()
