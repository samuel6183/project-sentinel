"""Optional integration test; CI provisions a disposable PostgreSQL service."""
import os, tempfile, unittest
from pathlib import Path
from sentinel_ops import database_source, engine

DSN=os.environ.get("SENTINEL_TEST_POSTGRES_DSN")
@unittest.skipUnless(DSN,"Disposable PostgreSQL service not configured")
class PostgreSQLTests(unittest.TestCase):
    def test_incremental_view_and_read_only(self):
        import psycopg
        with psycopg.connect(DSN,autocommit=True) as con:
            con.execute("DROP SCHEMA IF EXISTS sentinel_fixture CASCADE")
            con.execute("CREATE SCHEMA sentinel_fixture")
            con.execute("""CREATE TABLE sentinel_fixture.feed(
                sequence_id bigint PRIMARY KEY,event_id text,source text,provider text,
                reference text,timestamp timestamptz,status text,amount_minor bigint,
                currency text,actor_id text,approval_reference text)""")
            con.execute("CREATE VIEW sentinel_fixture.events AS SELECT * FROM sentinel_fixture.feed")
            def add(seq,eid,amount):
                con.execute("""INSERT INTO sentinel_fixture.feed VALUES
                    (%s,%s,'ledger','DemoBank','TEST-REF','2020-01-01T12:00:00Z',
                     'approved',%s,'KES',NULL,NULL)""",(seq,eid,amount))
            add(1,"PG1",10000)
            cfg=database_source.SourceConfig("postgresql",DSN,"sentinel_fixture.events","test-pg")
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    path=Path(tmp)/"dest.sqlite3"
                    self.assertEqual(database_source.sync(path,cfg,"tester")["checkpoint"],1)
                    self.assertEqual(database_source.sync(path,cfg,"tester")["source_rows"],0)
                    add(2,"PG2",10000)
                    self.assertEqual(database_source.sync(path,cfg,"tester")["inserted"],1)
                    add(3,"PG1",20000)
                    with self.assertRaises(ValueError):database_source.sync(path,cfg,"tester")
                    self.assertEqual(database_source.checkpoint(path,cfg),2)
                    self.assertEqual(engine.snapshot(path)["summary"]["events"],2)
            finally:con.execute("DROP SCHEMA sentinel_fixture CASCADE")
