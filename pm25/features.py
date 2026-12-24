"""Turn hourly data into one row per station, issue day and lead.

A forecast is issued after issue day D ends. Station features use hours up to D 23:00 only.
Weather for D+n is the forecast made about n*24 hours earlier, i.e. during D.
"""
import numpy as np
import pandas as pd
from .config import CFG, LEADS, WEATHER_VARS

FEATURES = ["today", "yesterday", "two_days_ago", "mean_7d", "evening", "city_today", "city_7d",
            "lead", "weekend", "temp", "humidity", "rain", "wind", "wind_u", "wind_v", "pressure"]


def load(con):
    obs = pd.read_sql("SELECT * FROM observations", con, parse_dates=["ts"])
    weather = pd.read_sql("SELECT * FROM weather", con, parse_dates=["ts"])
    return obs, weather


def daily_weather(w):
    w = w.copy()
    angle = np.deg2rad(w["wind_direction_10m"])
    w["wind_u"] = -w["wind_speed_10m"] * np.sin(angle)
    w["wind_v"] = -w["wind_speed_10m"] * np.cos(angle)
    w["target_date"] = w["ts"].dt.normalize()
    out = w.groupby(["target_date", "lead"]).agg(
        temp=("temperature_2m", "mean"), humidity=("relative_humidity_2m", "mean"),
        rain=("precipitation", "sum"), wind=("wind_speed_10m", "mean"),
        wind_u=("wind_u", "mean"), wind_v=("wind_v", "mean"),
        pressure=("surface_pressure", "mean"), hours=("ts", "size"))
    return out[out["hours"] == 24].drop(columns="hours").reset_index()


def daily_pm(obs):
    """Station-by-day table of 24-hour means, blank where too few hours are valid."""
    days = obs["ts"].dt.normalize()
    g = obs.groupby(["station_id", days.rename("date")])["pm25"].agg(["mean", "size"])
    daily = g["mean"].where(g["size"] >= CFG["data"]["min_hours_per_day"]).unstack("station_id")
    return daily.reindex(pd.date_range(daily.index.min(), daily.index.max(), name="date"))


def build(obs, weather):
    daily = daily_pm(obs)
    late = obs[obs["ts"].dt.hour >= 18]
    evening = (late.groupby([late["ts"].dt.normalize().rename("date"), "station_id"])["pm25"]
               .mean().unstack("station_id").reindex_like(daily))
    city = daily.mean(axis=1)
    wide = {"today": daily, "yesterday": daily.shift(1), "two_days_ago": daily.shift(2),
            "mean_7d": daily.rolling(7, min_periods=4).mean(), "evening": evening}
    base = pd.concat({k: v.stack(future_stack=True) for k, v in wide.items()}, axis=1).reset_index()
    base = base.rename(columns={"date": "issue_date"})
    base["city_today"] = base["issue_date"].map(city)
    base["city_7d"] = base["issue_date"].map(city.rolling(7, min_periods=4).mean())

    truth = daily.stack(future_stack=True).rename("actual").reset_index().rename(columns={"date": "target_date"})
    parts = []
    for n in LEADS:
        p = base.assign(lead=n, target_date=base["issue_date"] + pd.Timedelta(days=n))
        parts.append(p.merge(truth, how="left", on=["station_id", "target_date"]))
    rows = pd.concat(parts, ignore_index=True)
    rows["weekend"] = (rows["target_date"].dt.dayofweek >= 5).astype(int)
    rows = rows.merge(daily_weather(weather), how="left", on=["target_date", "lead"])
    # Forecasting starts from today's level, so today must be known.
    return rows.dropna(subset=["today", "mean_7d", "temp"]).reset_index(drop=True)
