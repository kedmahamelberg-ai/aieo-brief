import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from refresh_visitor_total import HOST, report_access_token, report_request, snapshot


class VisitorReport(unittest.TestCase):
    def test_cumulative_total_is_scoped_to_the_brief(self):
        req = report_request("2026-11-25")
        self.assertEqual(req["dimensionFilter"]["filter"]["stringFilter"]["value"], HOST)
        self.assertEqual(req["metrics"], [{"name": "totalUsers"}])
        self.assertNotIn("dimensions", req)
        report = {"rowCount": 1, "metricHeaders": [{"name": "totalUsers"}],
                  "rows": [{"metricValues": [{"value": "409"}]}]}
        self.assertEqual(snapshot(report, "2026-11-25", "2026-11-27")["count"], 409)
        for bad in ({}, dict(report, metadata={"subjectToThresholding": True})):
            with self.assertRaises(ValueError):
                snapshot(bad, "2026-11-25", "2026-11-27")

    def test_federation_uses_existing_token_and_missing_access_preserves_report(self):
        with patch.dict("os.environ", {"GA4_ACCESS_TOKEN": "test-only"}, clear=True):
            self.assertEqual(report_access_token(), "test-only")
        with patch.dict("os.environ", {}, clear=True), self.assertRaisesRegex(ValueError, "read-only GA4"):
            report_access_token()
