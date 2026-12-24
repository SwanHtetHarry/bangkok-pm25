"""Download station measurements and lead-time weather forecasts."""
import ssl
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import certifi
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from . import db
from .config import CFG, LEADS, WEATHER_VARS

STATIONS_URL = "https://air4thai.pcd.go.th/services/getNewAQI_JSON.php"
HISTORY_URL = "https://air4thai.com/forweb/getHistoryData.php"
ARCHIVE_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
LIVE_URL = "https://api.open-meteo.com/v1/forecast"
CERTS = Path(__file__).with_name("certs") / "letsencrypt-rsa.pem"


class Air4ThaiAdapter(HTTPAdapter):
    """Air4Thai's server sends the wrong intermediate certificate, so supply the right ones.

    Certificate and host name checks stay on. The file holds Let's Encrypt's published RSA
    intermediates (https://letsencrypt.org/certificates/), which lead to a root in certifi.
    """

    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context(cafile=certifi.where())
        ctx.load_verify_locations(CERTS)
        super().init_poolmanager(*args, ssl_context=ctx, **kwargs)


def session():
    s = requests.Session()
    retry = Retry(total=4, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    for host in ("https://air4thai.pcd.go.th/", "https://air4thai.com/"):
        s.mount(host, Air4ThaiAdapter(max_retries=retry))
    return s


def get_json(s, url, params=None):
    r = s.get(url, params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def parse_history(payload):
    """Keep valid readings only. Air4Thai marks missing values as null or a negative number."""
    return [(st["stationID"], x["DATETIMEDATA"][:16], float(x["PM25"]))
            for st in payload["stations"] for x in st["data"]
            if isinstance(x.get("PM25"), (int, float)) and x["PM25"] >= 0]


def collect_stations(con, s):
    found = [x for x in get_json(s, STATIONS_URL)["stations"]
             if CFG["city"]["area_match"].lower() in x["areaEN"].lower()]
    if not found:
        raise RuntimeError("No stations matched city.area_match")
    db.upsert(con, "stations", ("station_id", "name", "latitude", "longitude"),
              [(x["stationID"], x["nameEN"].strip(), float(x["lat"]), float(x["long"])) for x in found])
    return [x["stationID"] for x in found]


def collect_observations(con, s, station_ids, start, end):
    def one(sid):
        try:
            return sid, parse_history(get_json(s, HISTORY_URL, {
                "stationID": sid, "param": "PM25", "type": "hr", "sdate": start,
                "edate": end, "stime": "00", "etime": "23"})), None
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            return sid, [], repr(e)

    failed, total = [], 0
    with ThreadPoolExecutor(4) as pool:      # small on purpose: this is a public service
        for sid, rows, error in pool.map(one, station_ids):
            if error:
                failed.append((sid, error))
            db.upsert(con, "observations", ("station_id", "ts", "pm25"), rows)
            total += len(rows)
    if len(failed) > len(station_ids) / 2:
        raise RuntimeError(f"Most stations failed: {failed[:3]}")
    return total, failed


def _weather(s, url, start, end, names):
    c = CFG["city"]
    return get_json(s, url, {"latitude": c["latitude"], "longitude": c["longitude"],
                             "timezone": c["timezone"], "start_date": start, "end_date": end,
                             "hourly": ",".join(names)})["hourly"]


def collect_weather_archive(con, s, start, end):
    """previous_dayN is the forecast made about N*24 hours before the hour it describes."""
    names = [f"{v}_previous_day{n}" for v in WEATHER_VARS for n in LEADS]
    h = _weather(s, ARCHIVE_URL, start, end, names)
    for n in LEADS:
        cols = [h[f"{v}_previous_day{n}"] for v in WEATHER_VARS]
        db.upsert(con, "weather", ("ts", "lead", *WEATHER_VARS),
                  [(t.replace("T", " "), n, *vals) for t, *vals in zip(h["time"], *cols)
                   if None not in vals])


def live_weather(s, start, end):
    h = _weather(s, LIVE_URL, start, end, WEATHER_VARS)
    return [(t.replace("T", " "), *vals) for t, *vals in zip(h["time"], *(h[v] for v in WEATHER_VARS))]
