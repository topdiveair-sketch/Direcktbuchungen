"""Fixture checks for the public calendar monitor."""

from datetime import datetime, timedelta, timezone
import unittest

from scripts.check_direct_booking_calendar import check_calendar


class DirectBookingCalendarCheckTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 30, 23, 10, tzinfo=timezone.utc)
        self.calendar = {
            "live": True,
            "roomTechnical": "Bachblick",
            "year": 2026,
            "month": 12,
            "days": {"2026-12-30": "unknown", "2026-12-31": "booking"},
        }
        self.health = {
            "ok": True,
            "providers": [
                {"source": "booking_ical", "fresh": True, "occupied_nights": ["2026-12-31"]},
                {"source": "beds24_ical", "fresh": True, "occupied_nights": ["2026-12-31"]},
                {"source": "airbnb_ical", "fresh": True, "occupied_nights": []},
            ],
            "direct_occupied_nights": [],
        }
        self.snapshot = {
            "ok": True,
            "captured_at": (self.now - timedelta(seconds=180)).isoformat(),
        }

    def check(self):
        return check_calendar(self.calendar, self.health, self.snapshot, self.now)

    def test_calendar_and_import_agree_with_empty_airbnb_feed(self):
        self.assertEqual(self.check(), ([], []))
        self.calendar["days"]["2026-12-31"] = "pending"
        self.assertEqual(self.check(), ([], []))

    def test_reports_public_free_night_present_in_imports(self):
        self.calendar["days"]["2026-12-31"] = "free"
        errors, warnings = self.check()
        self.assertEqual(errors, ["Belegung importiert und öffentlich frei: 2026-12-31."])
        self.assertFalse(warnings)

    def test_reports_missing_provider_and_unknown_future_day(self):
        self.health["providers"].pop()
        del self.calendar["days"]["2026-12-31"]
        errors, warnings = self.check()
        self.assertTrue(any("airbnb_ical" in error for error in errors))
        self.assertTrue(any("2026-12-31" in error for error in errors))
        self.assertFalse(warnings)

    def test_stale_windows_snapshot_is_separate_from_live_calendar(self):
        self.snapshot["captured_at"] = (self.now - timedelta(seconds=181)).isoformat()
        errors, warnings = self.check()
        self.assertFalse(errors)
        self.assertEqual(warnings, ["Der separate Windows-Kalenderstand ist nicht aktuell bestätigt."])

    def test_recognizes_confirmed_direct_bookings(self):
        self.health["providers"][0]["occupied_nights"] = []
        self.health["providers"][1]["occupied_nights"] = []
        self.health["direct_occupied_nights"] = ["2026-12-31"]
        self.calendar["days"]["2026-12-31"] = "free"
        errors, warnings = self.check()
        self.assertEqual(len(errors), 1)
        self.assertIn("2026-12-31", errors[0])
        self.assertFalse(warnings)


if __name__ == "__main__":
    unittest.main()
