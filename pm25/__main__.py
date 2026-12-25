"""Commands: restore, collect, export, forecast, score, page, backtest."""
import argparse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
from . import archive, backtest, collect, db, features, model, page
from .config import CFG, LEADS, ROOT, WEATHER_VARS
from .record import on_time


def today():
    return datetime.now(ZoneInfo(CFG["city"]["timezone"])).date()


def do_collect(con, days):
    end = today()
    start = str(end - timedelta(days=days)) if days else CFG["data"]["start_date"]
    s = collect.session()
    ids = collect.collect_stations(con, s)
    n, failed = collect.collect_observations(con, s, ids, start, str(end))
    collect.collect_weather_archive(con, s, start, str(end))
    print(f"{n:,} readings from {len(ids) - len(failed)}/{len(ids)} stations, {start} to {end}")
    for sid, error in failed:
        print("FAILED", sid, error)


def do_backtest(con):
    results = backtest.run(features.build(*features.load(con)))
    table = backtest.score(results).round(2)
    print("MAE in ug/m3 by days ahead\n", table, sep="")
    table.to_csv(ROOT / "reports" / "backtest_mae.csv")
    rows = []
    for name in ("mean_7d", "ridge", "gbm"):
        for lead in LEADS:
            gain, low, high, n = backtest.gain_interval(results, name, lead)
            rows.append((name, lead, round(gain, 2), round(low, 2), round(high, 2), n))
    gains = pd.DataFrame(rows, columns=["method", "lead", "gain", "low", "high", "days"])
    gains.to_csv(ROOT / "reports" / "backtest_gain.csv", index=False)
    print("\nMAE gain over persistence, 95% interval\n", gains.to_string(index=False), sep="")


def do_forecast(con):
    issue = pd.Timestamp(today() - timedelta(days=1))      # last complete day
    # Never add to a published night: stations added after the cut-off would mark all of it as late.
    if con.execute("SELECT 1 FROM forecasts WHERE issue_date = ? LIMIT 1", (str(issue.date()),)).fetchone():
        print(f"The forecast issued after {issue.date()} is already published; nothing to do")
        return
    obs, weather = features.load(con)
    obs = obs[obs["ts"] < issue + pd.Timedelta(days=1)]
    live = pd.DataFrame(collect.live_weather(collect.session(), str(issue.date() + timedelta(days=1)),
                                             str(issue.date() + timedelta(days=max(LEADS)))),
                        columns=["ts", *WEATHER_VARS])
    live["ts"] = pd.to_datetime(live["ts"])
    live["lead"] = (live["ts"].dt.normalize() - issue).dt.days
    past = weather[weather["ts"] < issue + pd.Timedelta(days=1)]
    rows = features.build(obs, pd.concat([past, live], ignore_index=True))
    now = rows[rows["issue_date"] == issue].copy()
    if now.empty:
        raise SystemExit(f"No station has enough data for {issue.date()}; run collect first")
    name = CFG["model"]["name"]
    now["pred"] = model.predict(model.fit(name, model.known_by(rows, issue)), now)
    stamp = datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")
    added = db.publish(con, [(str(issue.date()), str(r.target_date.date()), r.lead, r.station_id, name,
                              round(r.pred, 2), round(r.today, 2), stamp) for r in now.itertuples()])
    print(f"Issued after {issue.date()} with {name}: {added} new forecasts")
    print(now.groupby("target_date")["pred"].agg(["mean", "min", "max", "size"]).round(1))


def do_restore(con):
    archive.restore(con)


def do_export(con):
    archive.export(con)


def do_page(con):
    print("Wrote", page.build(con, today()))


def do_score(con):
    f = pd.read_sql("SELECT * FROM forecasts", con, parse_dates=["issue_date", "target_date"])
    f = f[on_time(f)]
    obs, _ = features.load(con)
    done = obs[obs["ts"] < pd.Timestamp(today())]
    truth = features.daily_pm(done).stack().rename("actual").reset_index().rename(columns={"date": "target_date"})
    m = f.merge(truth, on=["station_id", "target_date"])
    if m.empty:
        print("No on-time forecast has a measured outcome yet")
        return
    m["model_mae"] = (m["pm25"] - m["actual"]).abs()
    m["persistence_mae"] = (m["persistence"] - m["actual"]).abs()
    print(m.groupby(["model", "lead"])[["model_mae", "persistence_mae"]].mean().round(2))


def main():
    p = argparse.ArgumentParser(prog="python -m pm25", description=__doc__)
    p.add_argument("command", choices=["restore", "collect", "export", "forecast", "score", "page", "backtest"])
    p.add_argument("--days", type=int, help="collect: only the last N days (default: full history)")
    a = p.parse_args()
    con = db.connect()
    try:
        do_collect(con, a.days) if a.command == "collect" else globals()[f"do_{a.command}"](con)
    finally:
        con.close()


if __name__ == "__main__":
    main()
