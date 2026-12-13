"""Disk-backed latest-row index for an explicitly requested shared reconciliation."""
from hashlib import file_digest
import json

import pyarrow.parquet as pq

from ba5_common import data, encode
from rm0_contract import FailureCode, TrialState
from y2_store import IntegrityError
from z17_merge import ChunkStore, projection

TABLE = """CREATE TABLE IF NOT EXISTS record (
    cid TEXT PRIMARY KEY, seq INTEGER NOT NULL, body BLOB NOT NULL
) WITHOUT ROWID"""


class DiskIndex:
    def __init__(self, db):
        self.db = db
        db.execute(TABLE)
        db.execute("DELETE FROM record")

    def __contains__(self, cid):
        return self.db.execute("SELECT 1 FROM record WHERE cid=?", (cid,)).fetchone() is not None

    def __getitem__(self, cid):
        result = self.get(cid)
        if result is None:
            raise KeyError(cid)
        return result

    def get(self, cid):
        row = self.db.execute("SELECT body FROM record WHERE cid=?", (cid,)).fetchone()
        return self.unpack(row[0]) if row else None

    @staticmethod
    def unpack(raw):
        pin, seq, scope, v2, data_hash, denominator, state, market, codes, seconds = json.loads(raw)
        return (pin, seq, scope, v2, data_hash, denominator, TrialState(state), market,
                tuple(map(FailureCode, codes)), seconds)

    @staticmethod
    def pack(cid, record):
        pin, seq, scope, v2, data_hash, denominator, state, market, codes, seconds = record
        blob = encode([pin, seq, scope, v2, data_hash, denominator, state.value, market,
                       [code.value for code in codes], seconds])
        return cid, seq, blob

    def admit_latest(self, rows):
        sql = ("INSERT INTO record VALUES(?,?,?) ON CONFLICT(cid) DO UPDATE "
               "SET seq=excluded.seq,body=excluded.body WHERE excluded.seq>record.seq")
        self.db.executemany(sql, (self.pack(cid, record) for cid, record in rows))

    def update(self, records):
        self.db.executemany("INSERT OR REPLACE INTO record VALUES(?,?,?)",
                            (self.pack(cid, record) for cid, record in records.items()))

    def items(self):
        for cid, raw in self.db.execute("SELECT cid,body FROM record ORDER BY cid"):
            yield cid, self.unpack(raw)


class Store(ChunkStore):
    def scan_to(self, db):
        self.index = DiskIndex(db)
        columns = ["key", "seq", "digest", "scope", "v2", "data_hash", "denominator",
                   "status", "market", "failure_code", "metrics_json"]
        for entry in self._manifest()["parts"]["cells"]:
            path = data(self.root / entry["file"])
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                    raise IntegrityError("existing knowledge part SHA mismatch")
            parquet = pq.ParquetFile(path)
            if parquet.metadata.num_rows != entry["rows"]:
                raise IntegrityError("existing knowledge part count mismatch")
            for batch in parquet.iter_batches(columns=columns, batch_size=4096, use_threads=False):
                self.index.admit_latest(
                    (row["key"], projection(row, row["digest"], row["seq"])) for row in batch.to_pylist())
