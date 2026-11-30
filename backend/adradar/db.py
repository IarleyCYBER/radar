"""Camada de acesso a dados.

SQLite (local e testes) é o driver executado neste repositório. O SQL das migrações é portátil e
foi validado em PostgreSQL 16. Para operação SaaS em PostgreSQL, ver docs/TECNICO.md (adaptador psycopg).
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

from .config import get_settings

_local = threading.local()
_lock = threading.RLock()


def business_tz():
    """Fuso de negócio (padrão America/Sao_Paulo). No Windows sem base tzdata, usa UTC-3 fixo (Brasil sem horário de verão desde 2019)."""
    from datetime import timedelta
    name = os.environ.get("ZEUS_TIMEZONE") or os.environ.get("ADRADAR_TIMEZONE") or "America/Sao_Paulo"
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return timezone(timedelta(hours=-3))


def today():
    """Data de "hoje" única para todo o sistema (evita divergência entre fuso do servidor e UTC)."""
    return datetime.now(business_tz()).date()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex}"


def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    if len(s) == 10:
        s += "T00:00:00+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class _PgConn:
    """Adaptador mínimo psycopg 3 com a mesma interface usada pelo restante do código (placeholders ? -> %s).
    ATENÇÃO: implementado, mas NÃO executado neste ambiente (driver psycopg indisponível offline). Ver docs/TECNICO.md."""

    def __init__(self, url: str):
        import psycopg  # type: ignore
        from psycopg.rows import dict_row  # type: ignore
        self._c = psycopg.connect(url, autocommit=True, row_factory=dict_row)

    def execute(self, sql: str, params: tuple = ()):
        if sql.strip().upper().startswith("PRAGMA"):
            return self._c.cursor()
        sql = sql.replace("BEGIN IMMEDIATE", "BEGIN").replace("%", "%%").replace("?", "%s")
        cur = self._c.cursor()
        cur.execute(sql, params)
        return cur

    def executescript(self, script: str):
        self._c.execute(script)

    def close(self):
        self._c.close()


def _connect(path: str):
    url = os.environ.get("ADRADAR_DATABASE_URL", "")
    if url.startswith("postgres"):
        return _PgConn(url)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def conn() -> sqlite3.Connection:
    path = get_settings().database_path
    c = getattr(_local, "conn", None)
    if c is None or getattr(_local, "path", None) != path:
        c = _connect(path)
        _local.conn = c
        _local.path = path
        _local.depth = 0
    return c


def close() -> None:
    c = getattr(_local, "conn", None)
    if c is not None:
        c.close()
        _local.conn = None


def rows(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    cur = conn().execute(sql, tuple(params))
    return [dict(r) for r in cur.fetchall()]


def is_postgres() -> bool:
    return os.environ.get("ADRADAR_DATABASE_URL", "").startswith("postgres")


def table_names() -> list[str]:
    if is_postgres():
        return [r["table_name"] for r in rows("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name")]
    return [r["name"] for r in rows("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]


def one(sql: str, params: Iterable[Any] = ()) -> dict | None:
    cur = conn().execute(sql, tuple(params))
    r = cur.fetchone()
    return dict(r) if r else None


def scalar(sql: str, params: Iterable[Any] = ()) -> Any:
    r = conn().execute(sql, tuple(params)).fetchone()
    return r[0] if r else None


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    cur = conn().execute(sql, tuple(params))
    return cur.rowcount


def insert(table: str, data: dict) -> dict:
    cols = list(data.keys())
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
    conn().execute(sql, tuple(_val(data[c]) for c in cols))
    return data


def insert_ignore(table: str, data: dict) -> bool:
    """Insere se não violar UNIQUE. Retorna True se inseriu (base da deduplicação)."""
    cols = list(data.keys())
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)}) ON CONFLICT DO NOTHING"
    cur = conn().execute(sql, tuple(_val(data[c]) for c in cols))
    return cur.rowcount == 1


def update(table: str, key: dict, data: dict) -> int:
    sets = ", ".join(f"{k} = ?" for k in data)
    where = " AND ".join(f"{k} = ?" for k in key)
    cur = conn().execute(f"UPDATE {table} SET {sets} WHERE {where}", tuple(_val(v) for v in data.values()) + tuple(key.values()))
    return cur.rowcount


def _val(v: Any) -> Any:
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, bool):
        return int(v)
    return v


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    """Transação reentrante (savepoints em níveis internos)."""
    c = conn()
    depth = getattr(_local, "depth", 0)
    name = f"sp{depth}"
    with _lock:
        if depth == 0:
            c.execute("BEGIN IMMEDIATE")
        else:
            c.execute(f"SAVEPOINT {name}")
        _local.depth = depth + 1
        try:
            yield c
        except BaseException:
            if depth == 0:
                c.execute("ROLLBACK")
            else:
                c.execute(f"ROLLBACK TO {name}")
                c.execute(f"RELEASE {name}")
            raise
        else:
            if depth == 0:
                c.execute("COMMIT")
            else:
                c.execute(f"RELEASE {name}")
        finally:
            _local.depth = depth


def migrate() -> list[str]:
    s = get_settings()
    c = conn()
    c.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    done = {r["version"] for r in rows("SELECT version FROM schema_migrations")}
    applied = []
    for f in sorted(Path(s.migrations_dir).glob("*.sql")):
        if f.stem in done:
            continue
        c.executescript(("BEGIN;\n" if not is_postgres() else "") + f.read_text(encoding="utf-8") + ("\nCOMMIT;" if not is_postgres() else ""))
        execute("INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)", (f.stem, now_iso()))
        applied.append(f.stem)
    return applied


def jload(s: str | None, default: Any = None) -> Any:
    if s in (None, ""):
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default
