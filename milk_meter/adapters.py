"""Leitura por snapshot autorizado e confirmação exclusivamente simulada."""
import sqlite3
from contextlib import closing
from pathlib import Path

class Rejected(Exception):
    pass

class ReplyLost(Exception):
    pass

class ShadowWriter:
    def __init__(self, path, *, reject=(), lose_reply=()):
        self.path = Path(path)
        self.reject = set(reject)
        self.lose_reply = set(lose_reply)

    def deliver(self, key):
        if key[1] in self.reject:
            raise Rejected
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS receipts (
                          farm_id TEXT, cycle_id TEXT, revision INTEGER,
                          PRIMARY KEY(farm_id,cycle_id,revision))""")
            db.execute("INSERT OR IGNORE INTO receipts VALUES (?,?,?)", key)
        if key[1] in self.lose_reply:
            self.lose_reply.remove(key[1])
            raise ReplyLost

def simulate(store, writer):
    rows = store.db.execute(
        """SELECT farm_id,cycle_id,revision FROM outbox WHERE farm_id=? AND status IN ('sombra','retentar')
           ORDER BY rowid""", (store.farm_id,)
    ).fetchall()
    report = {"simulado": 0, "rejeitado": 0, "retentar": 0}
    for row in rows:
        key = tuple(row)
        status, reason = "simulado", None
        try:
            writer.deliver(key)
        except Rejected:
            status, reason = "rejeitado", "conflito_simulado"
        except (ReplyLost, sqlite3.OperationalError):
            status, reason = "retentar", "resposta_indisponivel"
        with store.transaction():
            store.db.execute(
                """UPDATE outbox SET status=?,error=? WHERE farm_id=? AND cycle_id=? AND revision=?
                   AND status IN ('sombra','retentar')""", (status, reason, *key)
            )
        report[status] += 1
    return report
