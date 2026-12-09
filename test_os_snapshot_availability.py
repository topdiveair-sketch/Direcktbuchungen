"""Regression tests for the fail-closed OS occupancy contract."""
import sqlite3
import unittest
import json
from datetime import date, datetime, timedelta, timezone
from os_calendar_snapshot import validate, read, availability

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 9)
        self.now = datetime(2026, 12, 9, 18, tzinfo=timezone.utc).timestamp()
        self.payload = dict(room='Bachblick',publisher='a'*32,captured_at=datetime.fromtimestamp(self.now,timezone.utc).isoformat(),coverage_start=self.today.isoformat(),coverage_end=(self.today+timedelta(days=365)).isoformat(),blocked_nights=['2026-12-11','2026-12-16'],complete=True)
        self.conn = sqlite3.connect(':memory:')
        self.conn.execute('CREATE TABLE zab_os_occupancy(id INTEGER,payload TEXT,received REAL,captured REAL)')
        self.conn.execute('INSERT INTO zab_os_occupancy VALUES(1,?,?,?)',(json.dumps(self.payload),self.now,self.now))
    def tearDown(self):
        self.conn.close()
    def test_booked(self):
        self.assertFalse(availability(self.conn,date(2026,12,11),date(2026,12,12),self.now,self.today))
    def test_free(self):
        self.assertTrue(availability(self.conn,date(2026,12,12),date(2026,12,13),self.now,self.today))
    def test_overlapping(self):
        self.assertFalse(availability(self.conn,date(2026,12,10),date(2026,12,12),self.now,self.today))
    def test_outside_coverage(self):
        with self.assertRaises(ValueError):
            availability(self.conn,date(2027,12,8),date(2027,12,10),self.now,self.today)
    def test_stale(self):
        with self.assertRaises(ValueError):
            read(self.conn,self.now+181,self.today)
    def test_missing(self):
        self.conn.execute('DELETE FROM zab_os_occupancy')
        with self.assertRaises(ValueError):
            read(self.conn,self.now,self.today)
    def test_empty_confirmed(self):
        self.payload['blocked_nights']=[]
        validate(self.payload,self.now,self.today)
        self.conn.execute('UPDATE zab_os_occupancy SET payload=?',(json.dumps(self.payload),))
        self.assertTrue(availability(self.conn,date(2026,12,11),date(2026,12,12),self.now,self.today))
    def test_invalid_capture(self):
        self.payload['complete']=False
        with self.assertRaises(ValueError):
            validate(self.payload,self.now,self.today)

if __name__ == '__main__':
    unittest.main()
