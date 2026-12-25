# Bangkok PM2.5 forecaster

Forecasts the 24-hour mean PM2.5 at Bangkok monitoring stations 1, 2 and 3 days ahead, and stores each forecast so it can be scored against what was measured.

**Status:** milestones 1, 2 and 4 of 6 done (see [PLAN.md](PLAN.md)). A GitHub Actions job starts hourly from 20:37 to 04:37 Bangkok time. The first run after midnight does the work and the others stop. It collects new data, issues forecasts and commits both to `archive/`. It then refreshes the [public page](https://swanhtetharry.github.io/bangkok-pm25/), which shows every past forecast and its error.

## Results so far

Mean absolute error in µg/m³ (lower is better). Rolling-origin backtest, issue dates from 12 November 2026, refitted weekly.

| Days ahead | Same as today | 7-day mean | Ridge | Gradient boosting |
|---|---:|---:|---:|---:|
| 1 | 5.91 | 6.17 | **5.74** | 6.46 |
| 2 | 7.59 | **6.31** | 6.51 | 7.70 |
| 3 | 7.36 | **6.07** | 6.85 | 7.18 |

**The models are not yet reliably better than simple rules.** Ridge is slightly ahead for day 1, but its 95% interval against "same as today" includes zero at every lead. For days 2 and 3 the 7-day mean is better.

The backtest covers about 40 days in one season. Many stations do not make up for this, because they share the same weather. Intervals are in `reports/backtest_gain.csv`.

## Run it

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pm25 restore            # rebuild the database from archive/
.venv\Scripts\python -m pm25 collect --days 14  # fetch recent data
.venv\Scripts\python -m pm25 export             # save new data to archive/
.venv\Scripts\python -m pm25 backtest
.venv\Scripts\python -m pm25 forecast
.venv\Scripts\python -m pm25 score
.venv\Scripts\python -m pm25 page               # writes site/index.html
.venv\Scripts\python -m pytest
```

## How leakage is prevented

- Station features stop at the end of the issue day.
- Training uses only outcomes already measured on the issue date.
- Past weather inputs are the forecasts made 1, 2 or 3 days earlier, not later observations.
- Published forecasts are insert-only and carry a creation time.

## Known limits

- Air4Thai returned no data before October 2026, so nothing is known about other seasons.
- One weather point represents the whole city, and boundary-layer height (important for haze) was missing from the archive.
- Forecasts issued more than 6 hours after midnight are stored but not scored, because part of the target day is already known. This excludes the first batch, issued by hand on 24 December 2026.
- GitHub can delay or skip scheduled runs, so there are backup start times. These make a missed night less likely but cannot rule it out. Each run fetches 14 days, so missed readings are recovered, but a missed forecast is not backfilled.
- Air4Thai's server sends the wrong intermediate certificate, so `pm25/certs/` supplies Let's Encrypt's published ones. Certificate checks stay on. If Air4Thai changes certificate provider, this file may need updating.

## Data sources

- PM2.5 measurements: Air4Thai, Pollution Control Department, Thailand. Readings are unofficial copies and may later be revised by the source.
- Weather forecasts: [Open-Meteo](https://open-meteo.com/), CC BY 4.0. Daily values are computed from the hourly data.

This is a student project. Do not use it for health decisions; check Air4Thai for official readings.
