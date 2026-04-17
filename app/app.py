"""FastAPI backend for the What-If Scenarios Databricks App.

Connects to a Lakebase Autoscaling Postgres database and serves data to the
static frontend. When running inside Databricks Apps, Lakebase credentials are
minted via the injected service principal. When running locally, credentials
come from the Databricks CLI profile in config.yaml.
"""
from __future__ import annotations

import os
import random
import threading
import time
from pathlib import Path
from typing import Any

import psycopg2
import psycopg2.extras
import yaml
from databricks.sdk import WorkspaceClient
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).parent
STATIC_DIR = APP_DIR / "static"
CONFIG_PATH = APP_DIR / "config.yaml"

# Tables that are keyed by scenario_id and should be surfaced when a scenario
# is selected. Order matters for UI display.
SCENARIO_TABLES = [
    "holdings",
    "benchmarks",
    "tcosts",
    "risk_exposures",
    "optimization_inputs",
    "cov_matrix",
]


def _load_settings() -> dict[str, str]:
    endpoint = os.environ.get("LAKEBASE_ENDPOINT")
    database = os.environ.get("PGDATABASE", "databricks_postgres")
    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE")
    # Inside Databricks Apps a service principal is injected; ignore local
    # config.yaml so we don't try to load a non-existent CLI profile.
    in_databricks_app = bool(os.environ.get("DATABRICKS_APP_PORT")) or bool(
        os.environ.get("DATABRICKS_WORKSPACE_ID")
    )
    if CONFIG_PATH.exists() and not in_databricks_app:
        data = yaml.safe_load(CONFIG_PATH.read_text()) or {}
        endpoint = endpoint or data.get("lakebase_endpoint")
        database = data.get("pg_database", database)
        profile = profile or data.get("databricks_profile")
    if not endpoint:
        raise RuntimeError("LAKEBASE_ENDPOINT must be set via env or config.yaml")
    return {"endpoint": endpoint, "database": database, "profile": profile}


SETTINGS = _load_settings()
_CREDS: dict[str, Any] = {"host": None, "user": None, "token": None, "expires_at": 0.0}
_CREDS_LOCK = threading.Lock()
_COLS_CACHE: dict[str, list[dict]] = {}
_COLS_LOCK = threading.Lock()


def _workspace_client() -> WorkspaceClient:
    if SETTINGS.get("profile"):
        return WorkspaceClient(profile=SETTINGS["profile"])
    return WorkspaceClient()


def _refresh_credentials() -> None:
    w = _workspace_client()
    ep = w.postgres.get_endpoint(name=SETTINGS["endpoint"])
    host = ep.status.hosts.host
    user = w.current_user.me().user_name
    cred = w.postgres.generate_database_credential(endpoint=SETTINGS["endpoint"])
    _CREDS["host"] = host
    _CREDS["user"] = user
    _CREDS["token"] = cred.token
    # Tokens typically valid 1h; refresh 5 min early.
    _CREDS["expires_at"] = time.time() + 55 * 60


def _get_connection() -> psycopg2.extensions.connection:
    with _CREDS_LOCK:
        if not _CREDS["token"] or time.time() >= _CREDS["expires_at"]:
            _refresh_credentials()
        host, user, token = _CREDS["host"], _CREDS["user"], _CREDS["token"]
    return psycopg2.connect(
        host=host,
        user=user,
        password=token,
        dbname=SETTINGS["database"],
        sslmode="require",
        connect_timeout=10,
    )


def _fetch_all(sql: str, params: tuple = ()) -> list[dict]:
    conn = _get_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    finally:
        conn.close()
    return [_serialize_row(r) for r in rows]


def _exec(sql: str, params: tuple = ()) -> None:
    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def _serialize_row(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def _get_table_columns(table: str) -> list[dict]:
    """Returns [{name, data_type}, ...] in ordinal order. Cached per table."""
    with _COLS_LOCK:
        if table in _COLS_CACHE:
            return _COLS_CACHE[table]
    rows = _fetch_all(
        "SELECT column_name AS name, data_type AS data_type "
        "FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s "
        "ORDER BY ordinal_position",
        (table,),
    )
    with _COLS_LOCK:
        _COLS_CACHE[table] = rows
    return rows


def _coerce_value(value: Any, data_type: str) -> Any:
    """Convert a JSON-originated value to a type psycopg2 can bind cleanly."""
    if value is None or value == "":
        return None
    dt = (data_type or "").lower()
    if dt == "boolean":
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if s in ("true", "t", "1", "yes", "y"):
            return True
        if s in ("false", "f", "0", "no", "n"):
            return False
        return None
    if dt in ("integer", "bigint", "smallint"):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if dt in ("double precision", "real", "numeric"):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    # date, timestamp, timestamp without time zone, text, jsonb, etc. — psycopg2
    # handles ISO strings fine for dates/timestamps.
    return value


def _generate_unique_id(table: str, col: str, digits: int) -> int:
    low = 10 ** (digits - 1)
    high = 10 ** digits - 1
    for _ in range(50):
        candidate = random.randint(low, high)
        rows = _fetch_all(
            f'SELECT 1 FROM "{table}" WHERE "{col}" = %s', (candidate,)
        )
        if not rows:
            return candidate
    raise HTTPException(status_code=500, detail=f"could not mint unique {col}")


def _request_user(request: Request) -> str | None:
    headers = request.headers
    return (
        headers.get("x-forwarded-email")
        or headers.get("x-forwarded-preferred-username")
        or headers.get("x-forwarded-user")
    )


app = FastAPI(title="What-If Scenarios")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/user")
def current_user(request: Request) -> dict:
    user = _request_user(request)
    if not user:
        try:
            user = _workspace_client().current_user.me().user_name
        except Exception:
            user = None
    return {"user": user}


@app.get("/api/experiences")
def list_experiences() -> list[dict]:
    return _fetch_all(
        'SELECT experience_id, experience_name, description, analyst, timestamp '
        'FROM experiences ORDER BY timestamp DESC'
    )


@app.get("/api/experiences/{experience_id}")
def get_experience(experience_id: int) -> dict:
    rows = _fetch_all(
        'SELECT * FROM experiences WHERE experience_id = %s', (experience_id,)
    )
    if not rows:
        raise HTTPException(status_code=404, detail="experience not found")
    return rows[0]


@app.post("/api/experiences")
def create_experience(request: Request, payload: dict = Body(...)) -> dict:
    name = (payload.get("experience_name") or "").strip()
    description = (payload.get("description") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="experience_name is required")
    analyst = _request_user(request)
    if not analyst:
        try:
            analyst = _workspace_client().current_user.me().user_name
        except Exception:
            analyst = None
    experience_id = _generate_unique_id("experiences", "experience_id", 8)
    timestamp = int(time.time())
    _exec(
        'INSERT INTO experiences (experience_id, experience_name, description, '
        'analyst, timestamp) VALUES (%s, %s, %s, %s, %s)',
        (experience_id, name, description, analyst, timestamp),
    )
    return {
        "experience_id": experience_id,
        "experience_name": name,
        "description": description,
        "analyst": analyst,
        "timestamp": timestamp,
    }


@app.get("/api/experiences/{experience_id}/scenarios")
def list_scenarios(experience_id: int) -> list[dict]:
    return _fetch_all(
        'SELECT scenario_id, experience_id, description, analyst, timestamp '
        'FROM scenarios WHERE experience_id = %s ORDER BY timestamp DESC',
        (experience_id,),
    )


@app.get("/api/scenarios")
def list_all_scenarios() -> list[dict]:
    return _fetch_all(
        'SELECT scenario_id, experience_id, description, analyst, timestamp '
        'FROM scenarios ORDER BY timestamp DESC'
    )


@app.get("/api/scenarios/{scenario_id}")
def get_scenario_details(scenario_id: int) -> dict:
    out: dict[str, Any] = {}
    for table in SCENARIO_TABLES:
        try:
            rows = _fetch_all(
                f'SELECT * FROM "{table}" WHERE scenario_id = %s LIMIT 500',
                (scenario_id,),
            )
        except psycopg2.Error as e:
            rows = [{"error": str(e)}]
        out[table] = rows
    return out


@app.post("/api/scenarios")
def create_scenario(request: Request, payload: dict = Body(...)) -> dict:
    try:
        source_id = int(payload.get("source_scenario_id"))
        experience_id = int(payload.get("experience_id"))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="source_scenario_id and experience_id are required and must be integers",
        )
    description = (payload.get("description") or "").strip()
    if not description:
        raise HTTPException(status_code=400, detail="description is required")

    # Verify source scenario exists.
    src = _fetch_all(
        'SELECT 1 FROM scenarios WHERE scenario_id = %s', (source_id,)
    )
    if not src:
        raise HTTPException(status_code=404, detail="source scenario not found")

    analyst = _request_user(request)
    if not analyst:
        try:
            analyst = _workspace_client().current_user.me().user_name
        except Exception:
            analyst = None
    new_id = _generate_unique_id("scenarios", "scenario_id", 12)
    timestamp = int(time.time())

    # Clone each related table. Use a single connection/transaction so a
    # partial clone doesn't leak orphans.
    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            # Insert scenarios row itself (not cloned — freshly generated metadata).
            cur.execute(
                'INSERT INTO scenarios (scenario_id, experience_id, description, '
                'analyst, timestamp) VALUES (%s, %s, %s, %s, %s)',
                (new_id, experience_id, description, analyst, timestamp),
            )
            for table in SCENARIO_TABLES:
                cols = _get_table_columns(table)
                col_names = [c["name"] for c in cols]
                if "scenario_id" not in col_names:
                    continue
                others = [c for c in col_names if c != "scenario_id"]
                select_exprs = ", ".join(f'"{c}"' for c in others)
                insert_cols = ", ".join(['"scenario_id"'] + [f'"{c}"' for c in others])
                sql = (
                    f'INSERT INTO "{table}" ({insert_cols}) '
                    f'SELECT %s, {select_exprs} FROM "{table}" WHERE scenario_id = %s'
                )
                cur.execute(sql, (new_id, source_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "scenario_id": new_id,
        "experience_id": experience_id,
        "description": description,
        "analyst": analyst,
        "timestamp": timestamp,
        "cloned_from": source_id,
    }


@app.put("/api/scenarios/{scenario_id}")
def update_scenario(scenario_id: int, payload: dict = Body(...)) -> dict:
    """Accept a mapping {table_name: {column: value, ...}, ...} and UPDATE each
    table's row for this scenario_id. Only supported tables and existing columns
    are applied; unknown keys are ignored. scenario_id itself is never updated.
    """
    applied: dict[str, int] = {}
    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            for table in SCENARIO_TABLES:
                table_payload = payload.get(table)
                if not isinstance(table_payload, dict) or not table_payload:
                    continue
                cols = _get_table_columns(table)
                by_name = {c["name"]: c["data_type"] for c in cols}
                sets: list[str] = []
                values: list[Any] = []
                for col, raw in table_payload.items():
                    if col == "scenario_id" or col not in by_name:
                        continue
                    sets.append(f'"{col}" = %s')
                    values.append(_coerce_value(raw, by_name[col]))
                if not sets:
                    continue
                values.append(scenario_id)
                sql = (
                    f'UPDATE "{table}" SET {", ".join(sets)} '
                    f'WHERE scenario_id = %s'
                )
                cur.execute(sql, tuple(values))
                applied[table] = cur.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"scenario_id": scenario_id, "rows_updated": applied}


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def root() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))
