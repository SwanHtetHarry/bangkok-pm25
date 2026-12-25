import json
import ssl
from datetime import date
import numpy as np
import pandas as pd
import pytest
from pm25 import __main__ as main
from pm25 import archive, backtest, collect, db, features, model, page
from pm25.config import WEATHER_VARS
from pm25.record import on_time


@pytest.fixture
def raw():
    rng = np.random.default_rng(1)
    ts = pd.date_range("2026-10-01", "2026-11-30 23:00", freq="h")
    obs = pd.concat([pd.DataFrame({"station_id": s, "ts": ts, "pm25": rng.uniform(5, 60, len(ts))})
                     for s in ("a", "b", "c")], ignore_index=True)
    w = pd.concat([pd.DataFrame({"ts": ts, "lead": n, **{v: rng.uniform(1, 30, len(ts)) for v in WEATHER_VARS}})
                   for n in (1, 2, 3)], ignore_index=True)
    return obs, w


def test_invalid_readings_are_dropped():
    data = [{"DATETIMEDATA": "2026-12-01 00:00:00", "PM25": v} for v in (12.5, -1, None, 0)]
    rows = collect.parse_history({"stations": [{"stationID": "x", "data": data}]})
    assert [r[2] for r in rows] == [12.5, 0.0]


def test_daily_mean_needs_enough_hours(raw):
    obs, _ = raw
    cut = obs[~((obs.station_id == "a") & (obs.ts >= "2026-10-05 10:00") & (obs.ts < "2026-10-06"))]
    daily = features.daily_pm(cut)
    assert np.isnan(daily.loc["2026-10-05", "a"]) and daily.loc["2026-10-05", "b"] > 0


def test_features_ignore_the_future(raw):
    obs, w = raw
    day = pd.Timestamp("2026-11-10")
    changed = obs.copy()
    changed.loc[changed.ts >= day + pd.Timedelta(days=1), "pm25"] = 999
    pick = lambda r: r[r.issue_date <= day].sort_values(["station_id", "issue_date", "lead"])[features.FEATURES]
    pd.testing.assert_frame_equal(pick(features.build(obs, w)), pick(features.build(changed, w)))


def test_target_and_weather_match_the_lead(raw):
    obs, w = raw
    rows = features.build(obs, w)
    r = rows[(rows.station_id == "a") & (rows.issue_date == "2026-11-10") & (rows.lead == 2)].iloc[0]
    assert r.actual == pytest.approx(features.daily_pm(obs).loc["2026-11-12", "a"])
    sel = w[(w.lead == 2) & (w.ts.dt.normalize() == "2026-11-12")]
    assert r.temp == pytest.approx(sel.temperature_2m.mean())


def test_training_uses_only_known_outcomes(raw):
    rows = features.build(*raw)
    day = pd.Timestamp("2026-11-10")
    assert model.known_by(rows, day).target_date.max() == day


def test_backtest_prediction_unaffected_by_later_data(raw):
    obs, w = raw
    changed = obs.copy()
    changed.loc[changed.ts >= "2026-11-13", "pm25"] *= 5
    a, b = (backtest.run(features.build(o, w)).query("issue_date == '2026-11-12'") for o in (obs, changed))
    for name in ("ridge", "gbm"):
        np.testing.assert_allclose(a[name], b[name])


def test_published_forecast_cannot_be_overwritten(tmp_path):
    con = db.connect(tmp_path / "t.db")
    row = ("2026-12-01", "2026-12-02", 1, "a", "ridge", 20.0, 21.0, "now")
    assert db.publish(con, [row]) == 1
    assert db.publish(con, [row[:5] + (99.0,) + row[6:]]) == 0
    assert con.execute("SELECT pm25 FROM forecasts").fetchone()[0] == 20.0
    con.close()


def test_archive_round_trip_and_no_loss(tmp_path):
    a = db.connect(tmp_path / "a.db")
    db.upsert(a, "observations", ("station_id", "ts", "pm25"),
              [("x", "2026-11-30 23:00", 10.5), ("x", "2026-12-01 00:00", 11.0)])
    db.publish(a, [("2026-12-01", "2026-12-02", 1, "x", "ridge", 20.0, 21.0, "now")])
    archive.export(a, tmp_path / "arc")
    assert len(list((tmp_path / "arc" / "observations").glob("*.csv"))) == 2

    # A fresh database with only one new reading must not shrink the archive.
    b = db.connect(tmp_path / "b.db")
    db.upsert(b, "observations", ("station_id", "ts", "pm25"), [("x", "2026-12-01 01:00", 12.0)])
    db.publish(b, [("2026-12-01", "2026-12-02", 1, "x", "ridge", 99.0, 21.0, "later")])
    archive.export(b, tmp_path / "arc")
    c = db.connect(tmp_path / "c.db")
    archive.restore(c, tmp_path / "arc")
    assert [r[0] for r in c.execute("SELECT pm25 FROM observations ORDER BY ts")] == [10.5, 11.0, 12.0]
    assert c.execute("SELECT pm25 FROM forecasts").fetchall() == [(20.0,)]
    for con in (a, b, c):
        con.close()


def test_late_forecasts_are_not_scored():
    f = pd.DataFrame({"issue_date": pd.to_datetime(["2026-12-23"] * 2),
                      "created_at": ["2026-12-23T17:40:00+00:00", "2026-12-24T04:00:00+00:00"]})
    assert list(on_time(f)) == [True, False]      # 00:40 and 11:00 in Bangkok


def test_certificate_checks_stay_on():
    s = collect.session()
    ctx = s.get_adapter(collect.HISTORY_URL).poolmanager.connection_pool_kw["ssl_context"]
    assert s.verify is True and ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED


def test_database_folder_is_created(tmp_path):
    db.connect(tmp_path / "new" / "t.db").close()
    assert (tmp_path / "new" / "t.db").exists()


def test_page_data_is_complete_and_safe(tmp_path):
    con = db.connect(tmp_path / "p.db")
    db.upsert(con, "stations", ("station_id", "name", "latitude", "longitude"), [("x", "</script><b>", 1, 1), ("y", "Y", 1, 1)])
    hours = pd.date_range("2026-12-01", "2026-12-10 20:00", freq="h")
    db.upsert(con, "observations", ("station_id", "ts", "pm25"), [("x", f"{h:%Y-%m-%d %H:%M}", 20.0) for h in hours])
    db.publish(con, [("2026-12-08", "2026-12-09", 1, "x", "ridge", 25.0, 20.0, "2026-12-08T17:40:00+00:00")])
    html = page.build(con, "2026-12-10", tmp_path / "site").read_text(encoding="utf-8")
    con.close()
    raw_json = html.split('id="data">')[1].split("</script>")[0]
    data = json.loads(raw_json)
    assert data["stations"][0]["name"] == "</script><b>"       # survived, and did not end the script
    assert "2026-12-10" not in data["daily"]                    # today is incomplete
    assert data["daily"]["2026-12-09"] == [20.0, None]
    issue = data["issues"][0]
    assert issue["onTime"] and issue["leads"]["1"] == [25.0, None] and issue["week"] == [20.0, None]


def _night(con, issue, stations, created):
    db.publish(con, [(issue, "2026-12-26", 1, s, "ridge", 20.0, 21.0, created) for s in stations])


def test_repeat_run_cannot_make_a_night_late(tmp_path, monkeypatch):
    """A backup run after the cut-off must not add stations to a night that is already published."""
    con = db.connect(tmp_path / "r.db")
    _night(con, "2026-12-24", ["a"], "2026-12-24T17:20:00+00:00")
    monkeypatch.setattr(main, "today", lambda: date(2026, 12, 25))
    monkeypatch.setattr(main.features, "load", lambda con: pytest.fail("a repeat run must stop before forecasting"))
    main.do_forecast(con)
    assert con.execute("SELECT COUNT(*) FROM forecasts").fetchone()[0] == 1
    con.close()
