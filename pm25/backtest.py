"""Rolling-origin backtest: refit weekly, using only outcomes known at each issue date."""
import numpy as np
import pandas as pd
from . import model
from .config import CFG

METHODS = ["persistence", "mean_7d", "ridge", "gbm"]


def run(rows):
    first, step = pd.Timestamp(CFG["backtest"]["first_origin"]), CFG["backtest"]["refit_every_days"]
    scored = rows[rows["actual"].notna() & (rows["issue_date"] >= first)]
    out = []
    for start in pd.date_range(first, scored["issue_date"].max(), freq=f"{step}D"):
        test = scored[(scored["issue_date"] >= start)
                      & (scored["issue_date"] < start + pd.Timedelta(days=step))].copy()
        if test.empty:
            continue
        train = model.known_by(rows, start)
        test["persistence"] = test["today"]
        for name in ("ridge", "gbm"):
            test[name] = model.predict(model.fit(name, train), test)
        out.append(test)
    return pd.concat(out, ignore_index=True)


def score(results):
    return pd.DataFrame({m: (results[m] - results["actual"]).abs().groupby(results["lead"]).mean()
                         for m in METHODS})


def gain_interval(results, name, lead, draws=2000, block=5):
    """95% interval for the MAE gain over persistence.

    Stations share the same weather, so whole days are resampled, in blocks of nearby days.
    """
    r = results[results["lead"] == lead]
    gain = (r["persistence"] - r["actual"]).abs() - (r[name] - r["actual"]).abs()
    by_day = gain.groupby(r["target_date"]).mean().to_numpy()
    n, rng = len(by_day), np.random.default_rng(0)
    starts = rng.integers(0, n, (draws, int(np.ceil(n / block))))
    idx = ((starts[..., None] + np.arange(block)) % n).reshape(draws, -1)[:, :n]
    low, high = np.percentile(by_day[idx].mean(axis=1), [2.5, 97.5])
    return by_day.mean(), low, high, n
