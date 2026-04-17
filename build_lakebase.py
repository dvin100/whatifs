"""Create tables in Lakebase Autoscaling project whatif-scenarios and load CSVs."""
import csv
import re
import os
import sys
from datetime import datetime
from pathlib import Path

import psycopg
from databricks.sdk import WorkspaceClient

PROJECT = "whatif-scenarios"
ENDPOINT = f"projects/{PROJECT}/branches/production/endpoints/primary"
ARTIFACTS = Path(__file__).parent / "artifacts"
FILES = [
    "benchmarks.csv",
    "cov_matrix.csv",
    "experiences.csv",
    "holdings.csv",
    "optimization_inputs.csv",
    "risk_exposures.csv",
    "scenarios.csv",
    "tcosts.csv",
]

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?$")
INT_RE = re.compile(r"^-?\d+$")
FLOAT_RE = re.compile(r"^-?\d+\.\d+([eE][+-]?\d+)?$|^-?\d+[eE][+-]?\d+$|^-?\.\d+$")


def infer_col_type(values):
    non_empty = [v for v in values if v != "" and v is not None]
    if not non_empty:
        return "TEXT"
    is_bool = all(v in ("True", "False") for v in non_empty)
    if is_bool:
        return "BOOLEAN"
    is_ts = all(TS_RE.match(v) for v in non_empty)
    if is_ts:
        return "TIMESTAMP"
    is_date = all(DATE_RE.match(v) for v in non_empty)
    if is_date:
        return "DATE"
    is_int = all(INT_RE.match(v) for v in non_empty)
    if is_int:
        max_abs = max(abs(int(v)) for v in non_empty)
        return "BIGINT" if max_abs > 2_147_483_647 else "INTEGER"
    is_num = all(INT_RE.match(v) or FLOAT_RE.match(v) for v in non_empty)
    if is_num:
        return "DOUBLE PRECISION"
    return "TEXT"


def read_csv(path):
    """Read CSV, skipping blank rows created by stray \\r chars."""
    with open(path, newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        data = [row for row in reader if any(c.strip() for c in row)]
    return header, data


def sanitize(name):
    return re.sub(r"[^a-z0-9_]", "_", name.lower())


def build_ddl(table_name, header, rows, pk_col):
    cols_by_index = list(zip(*rows)) if rows else [[] for _ in header]
    defs = []
    sanitized_names = [sanitize(h) for h in header]
    for i, raw_name in enumerate(header):
        col = sanitized_names[i]
        t = infer_col_type(list(cols_by_index[i])) if rows else "TEXT"
        pk = " PRIMARY KEY" if col == pk_col else ""
        defs.append(f'  "{col}" {t}{pk}')
    ddl = f'CREATE TABLE "{table_name}" (\n' + ",\n".join(defs) + "\n);"
    return ddl, sanitized_names


def to_db_value(v, col_type):
    if v == "" or v is None:
        return None
    if col_type == "BOOLEAN":
        return v == "True"
    if col_type in ("INTEGER", "BIGINT"):
        return int(v)
    if col_type == "DOUBLE PRECISION":
        return float(v)
    if col_type == "DATE":
        return datetime.strptime(v, "%Y-%m-%d").date()
    if col_type == "TIMESTAMP":
        fmt = "%Y-%m-%d %H:%M:%S" + (".%f" if "." in v else "")
        if "T" in v:
            fmt = fmt.replace(" ", "T")
        return datetime.strptime(v, fmt)
    return v


def main():
    w = WorkspaceClient(profile="FEVM-DEMO")
    cred = w.postgres.generate_database_credential(endpoint=ENDPOINT)
    ep = w.postgres.get_endpoint(name=ENDPOINT)
    host = ep.status.hosts.host
    user = w.current_user.me().user_name
    conn_string = (
        f"host={host} dbname=databricks_postgres user={user} "
        f"password={cred.token} sslmode=require"
    )
    print(f"Connecting to {host} as {user}")
    with psycopg.connect(conn_string, autocommit=True) as conn:
        for fname in FILES:
            path = ARTIFACTS / fname
            table = fname[:-4]
            pk_col = "experience_id" if table == "experiences" else "scenario_id"
            header, rows = read_csv(path)
            ddl, sanitized_names = build_ddl(table, header, rows, pk_col)
            print(f"\n--- {table}: {len(rows)} rows, {len(header)} cols ---")
            # Re-compute col types for insertion
            col_types = []
            cols_by_index = list(zip(*rows)) if rows else [[] for _ in header]
            for i in range(len(header)):
                col_types.append(
                    infer_col_type(list(cols_by_index[i])) if rows else "TEXT"
                )
            with conn.cursor() as cur:
                cur.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE;')
                cur.execute(ddl)
                print(f"Created table {table}")
                if rows:
                    placeholders = ",".join(["%s"] * len(header))
                    col_list = ",".join(f'"{n}"' for n in sanitized_names)
                    insert_sql = (
                        f'INSERT INTO "{table}" ({col_list}) VALUES ({placeholders})'
                    )
                    records = [
                        tuple(
                            to_db_value(row[i], col_types[i])
                            for i in range(len(header))
                        )
                        for row in rows
                    ]
                    cur.executemany(insert_sql, records)
                    print(f"Inserted {len(records)} rows")
            # Refresh token if near expiry for next large operation? Fine for short runs.
    print("\nDone.")


if __name__ == "__main__":
    main()
