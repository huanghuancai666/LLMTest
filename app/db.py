"""SQLite storage layer for LLMTest console."""
import json
import os
import sqlite3
import threading
import time

from .builder import clean_nan

DATA_DIR = os.environ.get(
    "LLMTEST_DATA",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"),
)
DB_PATH = os.path.join(DATA_DIR, "llmtest.db")
_lock = threading.RLock()


def ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(os.path.join(DATA_DIR, "logs"), exist_ok=True)


def conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    return c


SCHEMA = """
CREATE TABLE IF NOT EXISTS services(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  base_url TEXT NOT NULL,
  api_key TEXT DEFAULT '',
  model TEXT NOT NULL,
  cards INTEGER DEFAULT 1,
  deploy_mode TEXT DEFAULT 'pd',
  p_cards INTEGER DEFAULT 0,
  d_cards INTEGER DEFAULT 0,
  tags TEXT DEFAULT '',
  description TEXT DEFAULT '',
  created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS machines(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  kind TEXT DEFAULT 'ssh',
  host TEXT DEFAULT '',
  port INTEGER DEFAULT 22,
  username TEXT DEFAULT 'root',
  password TEXT DEFAULT '',
  workdir TEXT DEFAULT '~/llmtest',
  evalscope_bin TEXT DEFAULT 'evalscope',
  python_bin TEXT DEFAULT 'python3',
  tags TEXT DEFAULT '',
  description TEXT DEFAULT '',
  status TEXT DEFAULT 'unknown',
  checked_at TEXT,
  created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS cases(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  type TEXT DEFAULT 'perf',
  params TEXT DEFAULT '{}',
  service_id INTEGER,
  description TEXT DEFAULT '',
  created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT UNIQUE NOT NULL,
  service_id INTEGER,
  machine_id INTEGER,
  case_ids TEXT DEFAULT '[]',
  description TEXT DEFAULT '',
  created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER,
  project_name TEXT,
  service_id INTEGER,
  service_name TEXT,
  machine_id INTEGER,
  machine_name TEXT,
  status TEXT DEFAULT 'queued',
  total_cases INTEGER DEFAULT 0,
  done_cases INTEGER DEFAULT 0,
  passed_cases INTEGER DEFAULT 0,
  started_at TEXT,
  finished_at TEXT,
  log_file TEXT,
  error TEXT
);
CREATE TABLE IF NOT EXISTS run_cases(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL,
  case_id INTEGER,
  case_name TEXT,
  case_type TEXT,
  idx INTEGER DEFAULT 0,
  status TEXT DEFAULT 'pending',
  started_at TEXT,
  finished_at TEXT,
  duration_s REAL,
  metrics TEXT,
  error TEXT,
  outputs_dir TEXT
);
CREATE INDEX IF NOT EXISTS ix_run_cases_run ON run_cases(run_id);
"""


def init():
    ensure_dirs()
    with _lock, conn() as c:
        c.executescript(SCHEMA)
        # lightweight migrations for columns added after first release
        have = {r["name"] for r in c.execute("PRAGMA table_info(services)")}
        for col, ddl in (("deploy_mode", "TEXT DEFAULT 'pd'"), ("p_cards", "INTEGER DEFAULT 0"), ("d_cards", "INTEGER DEFAULT 0")):
            if col not in have:
                c.execute("ALTER TABLE services ADD COLUMN %s %s" % (col, ddl))
        have_runs = {r["name"] for r in c.execute("PRAGMA table_info(runs)")}
        if "error" not in have_runs:
            c.execute("ALTER TABLE runs ADD COLUMN error TEXT")
        c.commit()
    # The DB stores api_key / machine passwords in plain text; restrict it to the
    # owner where the platform allows (no-op-ish on Windows, effective on Linux).
    try:
        os.chmod(DB_PATH, 0o600)
    except Exception:  # noqa: BLE001
        pass


def q(sql, args=()):
    with _lock, conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def q1(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def x(sql, args=()):
    with _lock, conn() as c:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid


# ---------------- generic entity helpers ----------------

FIELDS = {
    "services": ["name", "base_url", "api_key", "model", "cards", "deploy_mode", "p_cards", "d_cards", "tags", "description"],
    "machines": ["name", "kind", "host", "port", "username", "password", "workdir",
                 "evalscope_bin", "python_bin", "tags", "description"],
    "cases": ["name", "type", "params", "service_id", "description"],
    "projects": ["name", "service_id", "machine_id", "case_ids", "description"],
}
TABLE_OF = {"service": "services", "machine": "machines", "case": "cases", "project": "projects"}


def _norm(table, payload):
    out = {}
    for f in FIELDS[table]:
        if f in payload:
            v = payload[f]
            if f == "params" and not isinstance(v, str):
                v = json.dumps(v, ensure_ascii=False)
            if f == "case_ids" and not isinstance(v, str):
                v = json.dumps(v)
            out[f] = v
    if table == "services":
        # deployment mode: 'pd' (prefill/decode separated, default) or 'mixed'; cards = total P+D
        mode = str(out.get("deploy_mode") or "pd").strip().lower()
        out["deploy_mode"] = "mixed" if mode == "mixed" else "pd"
        if "cards" in out or "p_cards" in out or "d_cards" in out:
            if out["deploy_mode"] == "pd":
                p = int(out.get("p_cards") or 0)
                d = int(out.get("d_cards") or 0)
                if p or d:
                    out["p_cards"], out["d_cards"] = p, d
                    out["cards"] = p + d
            else:
                out["p_cards"], out["d_cards"] = 0, 0
    return out


def list_entities(kind):
    table = TABLE_OF[kind]
    return q(f"SELECT * FROM {table} ORDER BY id DESC")


def get_entity(kind, eid):
    return q1(f"SELECT * FROM {TABLE_OF[kind]} WHERE id=?", (eid,))


def create_entity(kind, payload):
    table = TABLE_OF[kind]
    data = _norm(table, payload)
    if not data:
        raise ValueError("empty payload")
    cols = ",".join(data)
    ph = ",".join("?" * len(data))
    return x(f"INSERT INTO {table}({cols}) VALUES({ph})", tuple(data.values()))


def update_entity(kind, eid, payload):
    table = TABLE_OF[kind]
    data = _norm(table, payload)
    # empty api_key / password means "keep existing"
    if data.get("api_key") == "" and "api_key" in data and table == "services":
        data.pop("api_key")
    if data.get("password") == "" and "password" in data and table == "machines":
        data.pop("password")
    if not data:
        return 0
    sets = ",".join(f"{k}=?" for k in data)
    x(f"UPDATE {table} SET {sets} WHERE id=?", tuple(data.values()) + (eid,))
    return eid


def delete_entity(kind, eid):
    x(f"DELETE FROM {TABLE_OF[kind]} WHERE id=?", (eid,))


# ---------------- runs ----------------

def create_run(project, service, machine, cases):
    rid = x(
        "INSERT INTO runs(project_id,project_name,service_id,service_name,machine_id,machine_name,"
        "status,total_cases,started_at,log_file) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (project["id"], project["name"], service["id"] if service else None,
         service["name"] if service else None, machine["id"], machine["name"],
         "queued", len(cases), time.strftime("%Y-%m-%d %H:%M:%S"), ""),
    )
    log_file = os.path.join(DATA_DIR, "logs", f"run_{rid}.log")
    x("UPDATE runs SET log_file=? WHERE id=?", (log_file, rid))
    for i, case in enumerate(cases):
        x("INSERT INTO run_cases(run_id,case_id,case_name,case_type,idx,status) VALUES(?,?,?,?,?,?)",
          (rid, case["id"], case["name"], case.get("type", "perf"), i, "pending"))
    return rid


def update_run(rid, **kw):
    if not kw:
        return
    sets = ",".join(f"{k}=?" for k in kw)
    x(f"UPDATE runs SET {sets} WHERE id=?", tuple(kw.values()) + (rid,))


def update_run_case(rcid, **kw):
    if not kw:
        return
    sets = ",".join(f"{k}=?" for k in kw)
    x(f"UPDATE run_cases SET {sets} WHERE id=?", tuple(kw.values()) + (rcid,))


def get_run(rid):
    run = q1("SELECT * FROM runs WHERE id=?", (rid,))
    if run:
        run["cases"] = q("SELECT * FROM run_cases WHERE run_id=? ORDER BY idx", (rid,))
        for c in run["cases"]:
            if c.get("metrics"):
                try:
                    c["metrics"] = clean_nan(json.loads(c["metrics"]))
                except Exception:  # noqa: BLE001
                    pass
    return run


def list_runs(limit=100, with_metrics=False):
    """Run list for tables/dashboard: case rows are trimmed (no metrics blob) unless asked."""
    runs = q("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))
    cols = "*" if with_metrics else "id, run_id, case_id, case_name, case_type, idx, status, duration_s, error"
    for r in runs:
        r["cases"] = q(f"SELECT {cols} FROM run_cases WHERE run_id=? ORDER BY idx", (r["id"],))
    return runs
