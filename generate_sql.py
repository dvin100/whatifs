"""Generate DDL and cleaned CSVs (strip blank rows) for each artifact CSV.

Writes:
  build/<table>.ddl.sql       - DROP+CREATE TABLE with PK and inferred types
  build/<table>.clean.csv     - CSV with only header + non-blank data rows
  build/load_all.sh           - helper script listing each file
"""
import csv
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
ART = ROOT / "artifacts"
BUILD = ROOT / "build"
BUILD.mkdir(exist_ok=True)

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
    if all(v in ("True", "False") for v in non_empty):
        return "BOOLEAN"
    if all(TS_RE.match(v) for v in non_empty):
        return "TIMESTAMP"
    if all(DATE_RE.match(v) for v in non_empty):
        return "DATE"
    if all(INT_RE.match(v) for v in non_empty):
        max_abs = max(abs(int(v)) for v in non_empty)
        return "BIGINT" if max_abs > 2_147_483_647 else "INTEGER"
    if all(INT_RE.match(v) or FLOAT_RE.match(v) for v in non_empty):
        return "DOUBLE PRECISION"
    return "TEXT"


def read_csv(path):
    with open(path, newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        rows = [r for r in reader if any(c.strip() for c in r)]
    return header, rows


def sanitize(name):
    return re.sub(r"[^a-z0-9_]", "_", name.lower())


def main():
    for fname in FILES:
        table = fname[:-4]
        pk_col = "experience_id" if table == "experiences" else "scenario_id"
        header, rows = read_csv(ART / fname)
        sanitized = [sanitize(h) for h in header]
        cols_by_index = list(zip(*rows)) if rows else [[] for _ in header]
        defs = []
        for i, raw in enumerate(header):
            col = sanitized[i]
            t = infer_col_type(list(cols_by_index[i])) if rows else "TEXT"
            pk = " PRIMARY KEY" if col == pk_col else ""
            defs.append(f'    "{col}" {t}{pk}')
        ddl = (
            f'DROP TABLE IF EXISTS "{table}" CASCADE;\n'
            f'CREATE TABLE "{table}" (\n'
            + ",\n".join(defs)
            + "\n);\n"
        )
        (BUILD / f"{table}.ddl.sql").write_text(ddl)

        # Write cleaned CSV: header + non-empty rows, normalized LF endings
        with open(BUILD / f"{table}.clean.csv", "w", newline="") as fh:
            writer = csv.writer(fh, quoting=csv.QUOTE_MINIMAL)
            writer.writerow(sanitized)
            for r in rows:
                writer.writerow(r)
        print(
            f"{table}: {len(rows)} rows, {len(header)} cols, pk={pk_col}"
        )


if __name__ == "__main__":
    main()
