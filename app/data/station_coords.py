"""Approximate WGS84 coordinates (lat, lng) for major Indian Railways stations."""

from __future__ import annotations

from pathlib import Path

STATION_COORDS: dict[str, tuple[float, float]] = {
    "NDLS": (28.6418, 77.2203),
    "NZM": (28.5889, 77.2512),
    "MTJ": (27.4767, 77.6731),
    "AGC": (27.1578, 78.0081),
    "GWL": (26.2156, 78.1828),
    "VGLJ": (25.4484, 78.5553),
    "BPL": (23.2687, 77.4126),
    "RKMP": (23.2215, 77.4394),
    "NGP": (21.1518, 79.0882),
    "BPQ": (19.8453, 79.3548),
    "WL": (17.9689, 79.6012),
    "KZJ": (17.9718, 79.5061),
    "SC": (17.4334, 78.5016),
    "HYB": (17.3924, 78.4673),
    "BZA": (16.5186, 80.6197),
    "MAS": (13.0827, 80.2755),
    "KOTA": (25.2237, 75.8814),
    "SWM": (26.0173, 76.3426),
    "NAD": (23.4573, 75.4176),
    "RTM": (23.3372, 75.0487),
    "BRC": (22.3106, 73.1809),
    "ST": (21.2051, 72.8409),
    "VAPI": (20.3712, 72.9056),
    "BVI": (19.2288, 72.8573),
    "MMCT": (18.9708, 72.8194),
    "CNB": (26.4539, 80.3507),
    "PRYJ": (25.4452, 81.8299),
    "BSB": (25.3268, 82.9866),
    "DDU": (25.2816, 83.1194),
    "GAYA": (24.8054, 84.9994),
    "PNME": (23.9873, 86.0265),
    "DHN": (23.7908, 86.4292),
    "ASN": (23.6913, 86.9737),
    "HWH": (22.5839, 88.3426),
    "KGP": (22.3396, 87.3247),
    "CTC": (20.4636, 85.8994),
    "BBS": (20.2665, 85.8436),
    "BAM": (19.2981, 84.7988),
    "VSKP": (17.7219, 83.2896),
    "INDB": (22.7170, 75.8685),
    "UJN": (23.1782, 75.7819),
    "JAT": (32.7069, 74.8806),
}


def _load_stations() -> None:
    # Local ODbL extract. Keep the curated coordinates above for known stations.
    with Path(__file__).with_name("india_stations.csv").open(encoding="utf-8") as rows:
        for row in rows:
            if row.startswith("#"):
                continue
            code, lat, lng = row.split(",")
            STATION_COORDS.setdefault(code, (float(lat), float(lng)))


_load_stations()


def get_station_coords(code: str | None) -> tuple[float | None, float | None]:
    if not code:
        return None, None
    coords = STATION_COORDS.get(code.strip().upper())
    return coords if coords else (None, None)


def read_coords(location: object) -> tuple[float, float] | None:
    """Read one intact coordinate pair within the Indian rail network's bounding box."""
    if not isinstance(location, dict):
        return None
    try:
        lat = float(location.get("latitude") or location.get("lat"))
        lng = float(location.get("longitude") or location.get("lng") or location.get("lon"))
    except (ValueError, TypeError, OverflowError):
        return None
    return (lat, lng) if 6 <= lat <= 38 and 68 <= lng <= 98 else None
