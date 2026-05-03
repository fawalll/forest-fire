"""
Integración con Open-Meteo (open-meteo.com).

La llamada se hace desde el servidor Django (no desde el navegador) por dos motivos:
1. Mantener el cliente simple, que solo habla con nuestra propia API.
2. Permitir, en el futuro, cachear o limitar las llamadas externas sin
   tocar el cliente.

Open-Meteo expone dos endpoints útiles:
- /v1/search       → geocoding (nombre de ciudad → lat/lon)
- /v1/forecast     → tiempo actual (temperatura, humedad, viento)

No requiere clave de API.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import requests

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


class WeatherError(Exception):
    """Error genérico al consultar Open-Meteo."""


@dataclass
class Weather:
    city: str
    temperature_c: float
    humidity_pct: float
    wind_kmh: float


def _geocode(city: str) -> tuple[float, float, str]:
    """Devuelve (lat, lon, nombre_resuelto) para la ciudad dada."""
    try:
        r = requests.get(
            GEOCODE_URL,
            params={"name": city, "count": 1, "language": "es", "format": "json"},
            timeout=5,
        )
        r.raise_for_status()
    except requests.RequestException as e:
        raise WeatherError(f"No se pudo contactar con el servicio de geocoding: {e}") from e

    data = r.json()
    results = data.get("results") or []
    if not results:
        raise WeatherError(f"Ciudad no encontrada: {city!r}")

    top = results[0]
    return float(top["latitude"]), float(top["longitude"]), top["name"]


def fetch_weather(city: str) -> Weather:
    """Devuelve el tiempo actual para `city`."""
    lat, lon, resolved_name = _geocode(city)

    try:
        r = requests.get(
            FORECAST_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
                "wind_speed_unit": "kmh",
            },
            timeout=5,
        )
        r.raise_for_status()
    except requests.RequestException as e:
        raise WeatherError(f"No se pudo contactar con Open-Meteo: {e}") from e

    payload = r.json()
    current = payload.get("current") or {}
    try:
        return Weather(
            city=resolved_name,
            temperature_c=float(current["temperature_2m"]),
            humidity_pct=float(current["relative_humidity_2m"]),
            wind_kmh=float(current["wind_speed_10m"]),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise WeatherError(f"Respuesta inesperada de Open-Meteo: {payload}") from e


def suggest_pf(weather: Weather) -> tuple[float, float]:
    """Sugiere (p, f) a partir del tiempo actual.

    Lógica orientativa pedida en el enunciado:
    - Viento fuerte (> 30 km/h)     → reduce p (los árboles caen).
    - Humedad alta (> 70%)          → aumenta p y aumenta f.
    - Temperatura alta (> 35°C)     → aumenta f.

    Partimos de un valor base realista del modelo (p >> f) y aplicamos
    multiplicadores acotados.
    """
    p = 0.01    # crecimiento base
    f = 0.0001  # rayo base

    if weather.wind_kmh > 30:
        p *= 0.5  # menos árboles crecen con viento fuerte

    if weather.humidity_pct > 70:
        p *= 1.5
        f *= 2.0

    if weather.temperature_c > 35:
        f *= 3.0

    # acotamos para no salirnos de [0, 1]
    p = max(0.0, min(1.0, p))
    f = max(0.0, min(1.0, f))
    return round(p, 6), round(f, 6)
