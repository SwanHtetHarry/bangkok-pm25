"""Rules for which published forecasts count towards the score."""
import pandas as pd
from .config import CFG

# A forecast counts only if issued within this many hours of the issue day ending.
MAX_DELAY_HOURS = 6


def on_time(f):
    """True for forecasts issued soon enough after the issue day to be fair."""
    created = pd.to_datetime(f["created_at"], utc=True).dt.tz_convert(CFG["city"]["timezone"]).dt.tz_localize(None)
    return created <= f["issue_date"] + pd.Timedelta(hours=24 + MAX_DELAY_HOURS)
