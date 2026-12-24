"""Build the public page: one HTML file with its data inside."""
import json
from datetime import datetime, timezone
import pandas as pd
from . import features
from .config import CFG, LEADS, ROOT
from .record import on_time

TEMPLATE = ROOT / "web" / "template.html"


def _values(series, ids):
    return [None if pd.isna(v) else round(float(v), 1) for v in series.reindex(ids)]


def page_data(con, today):
    """today: the current date in the city. Its readings are incomplete, so they are left out."""
    stations = con.execute("SELECT station_id, name FROM stations ORDER BY name").fetchall()
    ids = [s[0] for s in stations]
    obs, _ = features.load(con)
    daily = features.daily_pm(obs[obs["ts"] < pd.Timestamp(today)])
    week = daily.rolling(7, min_periods=4).mean()
    f = pd.read_sql("SELECT * FROM forecasts ORDER BY issue_date", con, parse_dates=["issue_date"])
    issues = []
    if len(f):
        f["on_time"] = on_time(f)
        for (day, model), g in f.groupby(["issue_date", "model"]):
            first = g[g["lead"] == g["lead"].min()].set_index("station_id")
            issues.append({
                "date": str(day.date()), "model": model, "created": g["created_at"].max(),
                "onTime": bool(g["on_time"].all()),
                "same": _values(first["persistence"], ids),
                "week": _values(week.loc[day], ids) if day in week.index else [None] * len(ids),
                "leads": {n: _values(g[g["lead"] == n].set_index("station_id")["pm25"], ids) for n in LEADS}})
    return {"city": CFG["city"]["name"], "timezone": CFG["city"]["timezone"],
            "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stations": [{"id": i, "name": n} for i, n in stations],
            "daily": {str(d.date()): _values(r, ids) for d, r in daily.iterrows()}, "issues": issues}


def build(con, today, out=ROOT / "site"):
    # "<" is escaped so that no station name can close the script element.
    data = json.dumps(page_data(con, today), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    out.mkdir(parents=True, exist_ok=True)
    html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", data)
    (out / "index.html").write_text(html, encoding="utf-8")
    return out / "index.html"
