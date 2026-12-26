"""SQLite state for session modes, mode events, quantified facts and director verdicts."""

import datetime as dt
import json
import re
import sqlite3
import threading
from pathlib import Path

KEY_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,63}")


def timestamp():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Refusal(ValueError):
    pass


class Store:
    def __init__(self, data):
        self.data = Path(data)
        self.data.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.data / "state.db", timeout=10, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma busy_timeout=10000")
        self.db.executescript(
            """
            create table if not exists session_modes(
                session_key text primary key, override_mode text not null default 'auto',
                last_auto text not null default 'moa', last_mode text not null default 'moa',
                updated text not null
            );
            create table if not exists mode_events(
                id integer primary key autoincrement, session_key text not null, mode text not null,
                reason text not null, explicit integer not null default 0, created text not null
            );
            create table if not exists facts(
                id integer primary key autoincrement, session_key text not null, engagement text not null default '',
                key text not null, value_json text not null, unit text not null default '',
                source text not null default '', created text not null
            );
            create table if not exists director_verdicts(
                id integer primary key autoincrement, session_key text not null, phase text not null,
                model text not null, verdict text not null, created text not null
            );
            create index if not exists facts_session on facts(session_key, created);
            """
        )
        self.db.commit()

    def close(self):
        with self.lock:
            self.db.close()

    def _legacy_key(self, session_key):
        if not str(session_key).startswith("local-"):
            return None
        row = self.db.execute(
            "select session_key from session_modes where session_key != ? "
            "and substr(session_key, -length(?)) = ? order by updated desc limit 1",
            (session_key, session_key, session_key),
        ).fetchone()
        return str(row[0]) if row else None

    def _ensure_session(self, session_key):
        if not self.db.execute("select 1 from session_modes where session_key=?", (session_key,)).fetchone():
            legacy = self._legacy_key(session_key)
            if legacy:
                self.db.execute(
                    "insert into session_modes(session_key, override_mode, last_auto, last_mode, updated) "
                    "select ?, override_mode, last_auto, last_mode, updated from session_modes where session_key=?",
                    (session_key, legacy),
                )
                self.db.execute("update mode_events set session_key=? where session_key=?", (session_key, legacy))
                self.db.execute("update facts set session_key=? where session_key=?", (session_key, legacy))
                self.db.execute(
                    "update director_verdicts set session_key=? where session_key=?", (session_key, legacy)
                )
                self.db.execute("delete from session_modes where session_key=?", (legacy,))
        self.db.execute(
            "insert or ignore into session_modes(session_key, updated) values(?,?)", (session_key, timestamp()),
        )

    def session(self, session_key):
        with self.lock:
            row = self.db.execute(
                "select override_mode, last_auto, last_mode, updated from session_modes where session_key=?",
                (session_key,),
            ).fetchone()
            if not row:
                legacy = self._legacy_key(session_key)
                if legacy:
                    row = self.db.execute(
                        "select override_mode, last_auto, last_mode, updated from session_modes where session_key=?",
                        (legacy,),
                    ).fetchone()
            if not row:
                return {"override_mode": "auto", "last_auto": "moa", "last_mode": "moa", "updated": ""}
            return dict(row)

    def set_override(self, session_key, mode):
        with self.lock:
            self._ensure_session(session_key)
            self.db.execute(
                "update session_modes set override_mode=?, last_mode=?, updated=? where session_key=?",
                (mode, mode if mode != "auto" else "moa", timestamp(), session_key),
            )
            self.db.commit()
        return self.session(session_key)

    def record_classification(self, session_key, mode, reason, explicit=False):
        with self.lock:
            self._ensure_session(session_key)
            now = timestamp()
            if explicit:
                self.db.execute(
                    "update session_modes set last_mode=?, updated=? where session_key=?",
                    (mode, now, session_key),
                )
            else:
                self.db.execute(
                    "update session_modes set last_auto=?, last_mode=?, updated=? where session_key=?",
                    (mode, mode, now, session_key),
                )
            self.db.execute(
                "insert into mode_events(session_key, mode, reason, explicit, created) values(?,?,?,?,?)",
                (session_key, mode, reason[:160], int(bool(explicit)), now),
            )
            self.db.execute(
                "delete from mode_events where id not in (select id from mode_events order by id desc limit 500)"
            )
            self.db.commit()

    def recent_events(self, session_key=None, limit=10):
        with self.lock:
            if session_key:
                rows = self.db.execute(
                    "select session_key, mode, reason, explicit, created from mode_events "
                    "where session_key=? order by id desc limit ?", (session_key, limit),
                ).fetchall()
            else:
                rows = self.db.execute(
                    "select session_key, mode, reason, explicit, created from mode_events order by id desc limit ?",
                    (limit,),
                ).fetchall()
            return [dict(row) for row in rows]

    def add_fact(self, session_key, key, value, engagement="", unit="", source=""):
        if not isinstance(key, str) or not KEY_RE.fullmatch(key):
            raise Refusal("invalid_fact_key")
        if isinstance(value, (dict, list, int, float, bool)) or value is None:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        else:
            encoded = json.dumps(str(value)[:1024], ensure_ascii=False, separators=(",", ":"))
        if len(encoded) > 2048:
            raise Refusal("fact_too_large")
        engagement = str(engagement or "")[:64]
        unit = str(unit or "")[:32]
        source = str(source or "")[:160]
        now = timestamp()
        with self.lock:
            self._ensure_session(session_key)
            cursor = self.db.execute(
                "insert into facts(session_key, engagement, key, value_json, unit, source, created) "
                "values(?,?,?,?,?,?,?)",
                (session_key, engagement, key, encoded, unit, source, now),
            )
            self.db.execute("delete from facts where id not in (select id from facts order by id desc limit 2000)")
            self.db.commit()
            return {"id": cursor.lastrowid, "session_key": session_key, "engagement": engagement, "key": key,
                    "value": json.loads(encoded), "unit": unit, "source": source, "created": now}

    def recent_facts(self, session_key=None, limit=12, engagement=None):
        with self.lock:
            query = "select session_key, engagement, key, value_json, unit, source, created from facts"
            clauses, params = [], []
            if session_key:
                clauses.append("session_key=?")
                params.append(session_key)
            if engagement:
                clauses.append("engagement=?")
                params.append(engagement)
            if clauses:
                query += " where " + " and ".join(clauses)
            query += " order by id desc limit ?"
            params.append(max(1, min(int(limit), 50)))
            rows = self.db.execute(query, params).fetchall()
        result = []
        for row in reversed(rows):
            item = dict(row)
            item["value"] = json.loads(item.pop("value_json"))
            result.append(item)
        return result

    def record_director(self, session_key, phase, model, verdict):
        with self.lock:
            self._ensure_session(session_key)
            self.db.execute(
                "insert into director_verdicts(session_key, phase, model, verdict, created) values(?,?,?,?,?)",
                (session_key, phase[:32], model[:96], verdict[:10000], timestamp()),
            )
            self.db.execute(
                "delete from director_verdicts where id not in "
                "(select id from director_verdicts order by id desc limit 300)"
            )
            self.db.commit()

    def recent_directors(self, session_key=None, limit=4):
        with self.lock:
            if session_key:
                rows = self.db.execute(
                    "select session_key, phase, model, verdict, created from director_verdicts "
                    "where session_key=? order by id desc limit ?", (session_key, limit),
                ).fetchall()
            else:
                rows = self.db.execute(
                    "select session_key, phase, model, verdict, created from director_verdicts "
                    "order by id desc limit ?", (limit,),
                ).fetchall()
            return [dict(row) for row in rows]

    def counts(self):
        with self.lock:
            return {
                table: self.db.execute(f"select count(*) from {table}").fetchone()[0]
                for table in ("session_modes", "mode_events", "facts", "director_verdicts")
            }
