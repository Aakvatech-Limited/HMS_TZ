"""Focused date and aggregation tests; run on supported v15 bench."""
import unittest
from datetime import date
from unittest.mock import patch

from hms_tz.hospital_audit import periods
from hms_tz.hospital_audit_extended import buckets


class TestHospitalAudit(unittest.TestCase):
    def test_rolling_period(self):
        with patch("hms_tz.hospital_audit.nowdate", return_value="2026-12-09"):
            end, recent, months = periods("2026-12-09")
        self.assertEqual((end - recent).days, 89)
        self.assertEqual(len(months), 12)
        self.assertEqual(months[0], date(2026, 1, 1))
        self.assertEqual(months[-1], date(2026, 12, 1))
        self.assertIn("Last 90 days", buckets(recent, recent, months))
        self.assertNotIn("Last 90 days", buckets(date(2026, 1, 1), recent, months))

    def test_month_boundary(self):
        with patch("hms_tz.hospital_audit.nowdate", return_value="2026-01-01"):
            _, recent, months = periods("2026-01-01")
        self.assertEqual(months[0], date(2025, 2, 1))
        self.assertEqual(buckets(date(2026, 1, 1), recent, months), ["2026-01", "Last 90 days"])
