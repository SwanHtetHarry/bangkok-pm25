import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
DB_PATH = ROOT / "data" / "pm25.db"
LEADS = (1, 2, 3)
WEATHER_VARS = ("temperature_2m", "relative_humidity_2m", "precipitation",
                "wind_speed_10m", "wind_direction_10m", "surface_pressure")
