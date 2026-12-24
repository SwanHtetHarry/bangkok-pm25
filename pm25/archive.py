"""Monthly CSV files are the lasting copy of the data; the SQLite file can be rebuilt from them."""
import csv
from .config import ROOT

ARCHIVE = ROOT / "archive"
TABLES = {  # table: (month column, sort order)
    "stations": (None, "station_id"),
    "observations": ("ts", "ts, station_id"),
    "weather": ("ts", "ts, lead"),
    "forecasts": ("issue_date", "issue_date, lead, station_id, model"),
}


def _write(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with temp.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(columns)
        w.writerows(rows)
    temp.replace(path)


def export(con, folder=ARCHIVE):
    # Load the files first, so exporting from an incomplete database cannot drop archived rows.
    restore(con, folder)
    for table, (month, order) in TABLES.items():
        columns = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        if month is None:
            _write(folder / f"{table}.csv", columns, con.execute(f"SELECT * FROM {table} ORDER BY {order}"))
            continue
        for (m,) in con.execute(f"SELECT DISTINCT substr({month}, 1, 7) FROM {table}").fetchall():
            _write(folder / table / f"{m}.csv", columns, con.execute(
                f"SELECT * FROM {table} WHERE substr({month}, 1, 7) = ? ORDER BY {order}", (m,)))


def restore(con, folder=ARCHIVE):
    """Add archived rows that the database lacks. Rows already there are kept.

    Published forecasts are the exception: the archived version always wins.
    """
    for table in TABLES:
        verb = "REPLACE" if table == "forecasts" else "IGNORE"
        for path in [folder / f"{table}.csv", *sorted((folder / table).glob("*.csv"))]:
            if not path.exists():
                continue
            with path.open(newline="", encoding="utf-8") as f:
                reader = csv.reader(f)
                columns = next(reader)
                rows = ([v if v != "" else None for v in r] for r in reader)
                con.executemany(f"INSERT OR {verb} INTO {table}({','.join(columns)}) "
                                f"VALUES({','.join('?' * len(columns))})", rows)
    con.commit()
