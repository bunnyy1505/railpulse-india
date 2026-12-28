"""Searchable Indian Railways station directory combining catalog stops and major junctions."""

from __future__ import annotations

from dataclasses import dataclass

from app.data.trains_catalog import CATALOG_TRAINS


@dataclass(frozen=True)
class StationInfo:
    code: str
    name: str
    state: str = ""
    aliases: tuple[str, ...] = ()


_EXTRA_STATIONS: tuple[StationInfo, ...] = (
    StationInfo("NZM", "Hazrat Nizamuddin", "Delhi", ("delhi", "nizamuddin")),
    StationInfo("ANVT", "Anand Vihar Terminal", "Delhi", ("delhi",)),
    StationInfo("CSMT", "Chhatrapati Shivaji Maharaj Terminus", "Maharashtra", ("mumbai", "vt", "cst")),
    StationInfo("BDTS", "Bandra Terminus", "Maharashtra", ("mumbai", "bandra")),
    StationInfo("LTT", "Lokmanya Tilak Terminus", "Maharashtra", ("mumbai", "kurla")),
    StationInfo("DR", "Dadar", "Maharashtra", ("mumbai",)),
    StationInfo("PUNE", "Pune Jn", "Maharashtra", ("pune",)),
    StationInfo("ADI", "Ahmedabad Jn", "Gujarat", ("ahmedabad",)),
    StationInfo("JP", "Jaipur Jn", "Rajasthan", ("jaipur",)),
    StationInfo("LKO", "Lucknow Charbagh", "Uttar Pradesh", ("lucknow",)),
    StationInfo("PNBE", "Patna Jn", "Bihar", ("patna",)),
    StationInfo("SBC", "KSR Bengaluru City", "Karnataka", ("bangalore", "bengaluru")),
    StationInfo("YPR", "Yesvantpur Jn", "Karnataka", ("bangalore", "bengaluru")),
    StationInfo("ERS", "Ernakulam Jn", "Kerala", ("kochi", "cochin")),
    StationInfo("TVC", "Thiruvananthapuram Central", "Kerala", ("trivandrum",)),
    StationInfo("MS", "Chennai Egmore", "Tamil Nadu", ("chennai", "egmore")),
    StationInfo("CBE", "Coimbatore Jn", "Tamil Nadu", ("coimbatore",)),
    StationInfo("GHY", "Guwahati", "Assam", ("guwahati",)),
    StationInfo("SDAH", "Sealdah", "West Bengal", ("kolkata",)),
    StationInfo("INDB", "Indore Jn", "Madhya Pradesh", ("indore",)),
    StationInfo("UJN", "Ujjain Jn", "Madhya Pradesh", ("ujjain",)),
    StationInfo("JAT", "Jammu Tawi", "Jammu & Kashmir", ("jammu",)),
    StationInfo("ASR", "Amritsar Jn", "Punjab", ("amritsar",)),
    StationInfo("CDG", "Chandigarh", "Chandigarh", ("chandigarh",)),
    StationInfo("DDN", "Dehradun", "Uttarakhand", ("dehradun",)),
    StationInfo("RNC", "Ranchi", "Jharkhand", ("ranchi",)),
    StationInfo("JBP", "Jabalpur", "Madhya Pradesh", ("jabalpur",)),
    StationInfo("KCG", "Kacheguda", "Telangana", ("hyderabad",)),
    StationInfo("TPTY", "Tirupati", "Andhra Pradesh", ("tirupati",)),
    StationInfo("VAPI", "Vapi", "Gujarat", ("vapi",)),
    StationInfo("NAD", "Nagda Jn", "Madhya Pradesh", ("nagda",)),
)


def _build_station_index() -> dict[str, StationInfo]:
    index: dict[str, StationInfo] = {}
    for train in CATALOG_TRAINS:
        for st in train.stops:
            if st.station_code not in index:
                city_aliases: list[str] = []
                if st.station_code == "MMCT":
                    city_aliases.append("mumbai")
                elif st.station_code == "NDLS":
                    city_aliases.append("delhi")
                elif st.station_code == "HWH":
                    city_aliases.append("kolkata")
                elif st.station_code == "MAS":
                    city_aliases.append("chennai")
                elif st.station_code == "BSB":
                    city_aliases.append("banaras")
                elif st.station_code == "HYB":
                    city_aliases.append("hyderabad")
                elif st.station_code == "SC":
                    city_aliases.append("hyderabad")
                index[st.station_code] = StationInfo(
                    code=st.station_code,
                    name=st.station_name,
                    state=st.state,
                    aliases=tuple(city_aliases),
                )
    for info in _EXTRA_STATIONS:
        if info.code not in index:
            index[info.code] = info
    return index


STATION_INDEX: dict[str, StationInfo] = _build_station_index()


def search_stations(query: str, limit: int = 8) -> list[StationInfo]:
    """Search stations by code, name, state, or common city alias."""
    cleaned = query.strip().lower()
    if not cleaned:
        featured = ("NDLS", "MMCT", "HWH", "MAS", "SBC", "HYB", "BSB", "BPL")
        return [STATION_INDEX[c] for c in featured if c in STATION_INDEX][:limit]

    scored: list[tuple[int, StationInfo]] = []
    for info in STATION_INDEX.values():
        score = 0
        code_l = info.code.lower()
        name_l = info.name.lower()
        state_l = info.state.lower()
        alias_blob = " ".join(info.aliases).lower()

        if code_l == cleaned:
            score += 200
        elif code_l.startswith(cleaned):
            score += 120
        elif cleaned in code_l:
            score += 80

        if name_l.startswith(cleaned):
            score += 100
        elif cleaned in name_l:
            score += 70

        if cleaned in alias_blob:
            score += 65
        if cleaned in state_l:
            score += 30

        if score > 0:
            scored.append((score, info))

    scored.sort(key=lambda item: (-item[0], item[1].code))
    return [info for _, info in scored[:limit]]


# Canonical primary hub per major metro so typing a city name resolves to its busiest junction.
_CITY_PRIMARY_HUB: dict[str, str] = {
    "delhi": "NDLS",
    "new delhi": "NDLS",
    "mumbai": "MMCT",
    "bombay": "MMCT",
    "chennai": "MAS",
    "madras": "MAS",
    "hyderabad": "SC",
    "secunderabad": "SC",
    "bangalore": "SBC",
    "bengaluru": "SBC",
    "kolkata": "HWH",
    "calcutta": "HWH",
    "howrah": "HWH",
    "varanasi": "BSB",
    "banaras": "BSB",
    "vizag": "VSKP",
    "visakhapatnam": "VSKP",
    "vijayawada": "BZA",
    "bhopal": "BPL",
}


def primary_hub(city: str) -> str | None:
    return _CITY_PRIMARY_HUB.get(city.strip().lower())


def resolve_station_code(raw: str) -> str:
    """Resolve user input (code or city/name) to an uppercase station code."""
    cleaned = raw.strip()
    lower = cleaned.lower()
    if lower in _CITY_PRIMARY_HUB:
        return _CITY_PRIMARY_HUB[lower]
    upper = cleaned.upper()
    if upper in STATION_INDEX:
        return upper
    matches = search_stations(cleaned, limit=1)
    if matches:
        return matches[0].code
    return upper
