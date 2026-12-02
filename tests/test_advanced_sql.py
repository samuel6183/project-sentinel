import sqlite3
import unittest
from pathlib import Path

class AdvancedSQLTests(unittest.TestCase):
    def test_rolling_rate_rank_and_quality(self):
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE transactions(transaction_id TEXT, provider TEXT, timestamp TEXT, status TEXT, actual_settlement REAL, expected_settlement REAL)")
            db.executemany("INSERT INTO transactions VALUES (?,?,?,?,?,?)", [
                ("a","P","2026-01-01","approved",100,100),
                ("b","P","2026-01-02","failed",0,20),
                ("c","P","2026-01-02","approved",85,100),
                ("d","Q","2026-01-02","approved",None,10)])
            sql = (Path(__file__).resolve().parents[1]/"sql/advanced_analysis.sql").read_text()
            queries = [q.strip() for q in sql.split(";") if q.strip()]
            # The introductory comment contains a semicolon, so strip comments before splitting.
            sql = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
            queries = [q.strip() for q in sql.split(";") if q.strip()]
            rolling, ranks, quality = [db.execute(q).fetchall() for q in queries]
            self.assertAlmostEqual(rolling[1][-1], 2/3)
            self.assertEqual([r[0] for r in ranks], ["b","c"])
            self.assertEqual(quality[1], ("Q",1,1,0))
