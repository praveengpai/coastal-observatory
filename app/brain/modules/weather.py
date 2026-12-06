"""Daily weather and tide for the project area (one series: entity region/default)."""
from ..registry import ALL, ModuleDef, obs
from ...models import Weather

COLS = {"rain_mm": ("weather.rain_mm", "mm"), "temp_max": ("weather.temp_max", "C"), "rh_mean": ("weather.rh_mean", "%"),
        "tide_max_m": ("weather.tide_max_m", "m")}


def extract(ctx):
    q = ctx.db.query(Weather)
    if ctx.since:
        q = q.filter(Weather.day >= ctx.since)
    for w in q:
        for col, (code, unit) in COLS.items():
            v = getattr(w, col)
            if v is not None:
                yield {"entity_type": "region", "entity_id": "default", "observed_at": w.day, "code": code,
                       "value": v, "unit": unit, "source_ref": f"weather:{w.day.isoformat()}"}


R = ("region",)
MODULE = ModuleDef(
    name="weather", label_en="Weather and tide", label_ml="കാലാവസ്ഥയും വേലിയേറ്റവും", entities=R,
    observations=[
        obs("weather.rain_mm", "Rainfall", "മഴ", unit="mm", entity_types=R, roles=ALL),
        obs("weather.temp_max", "Maximum temperature", "കൂടിയ താപനില", unit="C", entity_types=R, roles=ALL),
        obs("weather.rh_mean", "Mean relative humidity", "ശരാശരി ആർദ്രത", unit="%", entity_types=R, roles=ALL),
        obs("weather.tide_max_m", "Highest tide", "ഉയർന്ന വേലിയേറ്റം", unit="m", entity_types=R, roles=ALL),
    ],
    extract=extract)
