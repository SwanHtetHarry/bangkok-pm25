# Plan: Bangkok PM2.5 forecaster

**Goal:** every day, publish a forecast of mean PM2.5 for the next 1, 2 and 3 days at each Bangkok station, then score it publicly against what was measured.

## Design decisions

| Decision | Choice | Why |
|---|---|---|
| Measurements | Air4Thai (Pollution Control Department) | Real hourly station readings, no key |
| Weather | Open-Meteo, archived by forecast lead time | Training sees the weather *forecast* available at the time, not the later truth |
| Target | 24-hour mean, 1 to 3 days ahead | Matches how Thai PM2.5 limits are expressed |
| Bar to beat | "Same as today" and 7-day mean | A model that cannot beat these is not useful |
| Validation | Rolling origin, refitted weekly | Copies live use; never trains on the future |
| Storage | SQLite first | No server needed; can move to PostgreSQL |

## Main risk
Air4Thai returned no data before October 2026 when checked on 2026-12-24. The history covers one season only, so early results say nothing about the rest of the year. Collect daily from the start.

## Milestones
1. **Foundation:** collection, database, leakage-safe backtest, first forecasts, tests.
2. **Run daily:** GitHub Actions job, durable data archive, alert when a run fails.
3. **Serve:** FastAPI endpoints, Dockerfile, CI.
4. **Public page:** today's forecast beside the full record of past forecasts and errors.
5. **Monitor:** compare live error with the baseline; retrain on a schedule and promote a new model only if it wins.
6. **Write up:** results, failures and limits; add to the portfolio.
