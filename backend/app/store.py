"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            # 出处核验明细与附图勘误独立成表，不进入通用 modules 口径。
            db.execute(
                "CREATE TABLE IF NOT EXISTS source_citations ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS source_corrigenda ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}

    # --- 出处核验明细 / 附图勘误（独立表，不混入通用模块口径） ---

    def citation_rows(self) -> list[dict]:
        with closing(self.connect()) as db:
            return [
                json.loads(encoded)
                for (encoded,) in db.execute(
                    "SELECT payload FROM source_citations ORDER BY id"
                )
            ]

    def corrigendum_rows(self) -> list[dict]:
        with closing(self.connect()) as db:
            return [
                json.loads(encoded)
                for (encoded,) in db.execute(
                    "SELECT payload FROM source_corrigenda ORDER BY id"
                )
            ]

    def insert_citation(self, payload: dict) -> dict:
        return self._insert_payload("source_citations", payload)

    def insert_corrigendum(self, payload: dict) -> dict:
        return self._insert_payload("source_corrigenda", payload)

    def update_corrigendum(self, entry_id: int, patch: dict) -> dict | None:
        with closing(self.connect()) as db, db:
            row = db.execute(
                "SELECT payload FROM source_corrigenda WHERE id=?", (entry_id,)
            ).fetchone()
            if row is None:
                return None
            payload = json.loads(row[0])
            payload.update(patch)
            db.execute(
                "UPDATE source_corrigenda SET payload=? WHERE id=?",
                (json.dumps(payload, ensure_ascii=False), entry_id),
            )
            return payload

    def update_citation(self, entry_id: int, patch: dict) -> dict | None:
        with closing(self.connect()) as db, db:
            row = db.execute(
                "SELECT payload FROM source_citations WHERE id=?", (entry_id,)
            ).fetchone()
            if row is None:
                return None
            payload = json.loads(row[0])
            payload.update(patch)
            db.execute(
                "UPDATE source_citations SET payload=? WHERE id=?",
                (json.dumps(payload, ensure_ascii=False), entry_id),
            )
            return payload

    def _insert_payload(self, table: str, payload: dict) -> dict:
        with closing(self.connect()) as db, db:
            cur = db.execute(
                f"INSERT INTO {table}(payload) VALUES (?)",
                (json.dumps(payload, ensure_ascii=False),),
            )
            stored = dict(payload)
            stored["id"] = cur.lastrowid
            db.execute(
                f"UPDATE {table} SET payload=? WHERE id=?",
                (json.dumps(stored, ensure_ascii=False), cur.lastrowid),
            )
            return stored


store = Store()
