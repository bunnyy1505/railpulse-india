"""Curated catalog of major Indian Railways trains for instant search, demo simulation, and NL matching."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CatalogStop:
    station_code: str
    station_name: str
    state: str
    distance_km: float
    day: int
    arrival: str | None  # "HH:MM" in IST (None for origin)
    departure: str | None  # "HH:MM" in IST (None for terminal)
    halt_minutes: int
    platform: str


@dataclass(frozen=True)
class CatalogTrain:
    train_number: str
    train_name: str
    train_type: str
    runs_on: tuple[str, ...]
    corridor: str
    avg_recovery_per_100km: float  # Typical schedule padding/recovery rate
    congestion_index: float  # 0.0 (low) to 1.0 (high)
    aliases: tuple[str, ...] = field(default_factory=tuple)
    is_featured: bool = True
    stops: tuple[CatalogStop, ...] = field(default_factory=tuple)

    @property
    def total_distance_km(self) -> float:
        return self.stops[-1].distance_km if self.stops else 0.0


ALL_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


CATALOG_TRAINS: tuple[CatalogTrain, ...] = (
    CatalogTrain(
        train_number="12952",
        train_name="Mumbai Tejas Rajdhani Express",
        train_type="Rajdhani",
        runs_on=ALL_DAYS,
        corridor="Delhi–Mumbai (WR)",
        avg_recovery_per_100km=3.8,
        congestion_index=0.42,
        aliases=("mumbai rajdhani", "tejas rajdhani", "delhi to mumbai rajdhani"),
        stops=(
            CatalogStop("NDLS", "New Delhi", "Delhi", 0, 1, None, "16:55", 0, "3"),
            CatalogStop("KOTA", "Kota Jn", "Rajasthan", 465, 1, "21:30", "21:40", 10, "1"),
            CatalogStop("RTM", "Ratlam Jn", "Madhya Pradesh", 731, 2, "00:38", "00:41", 3, "4"),
            CatalogStop("BRC", "Vadodara Jn", "Gujarat", 992, 2, "03:45", "03:55", 10, "1"),
            CatalogStop("ST", "Surat", "Gujarat", 1122, 2, "05:13", "05:18", 5, "1"),
            CatalogStop("BVI", "Borivali", "Maharashtra", 1354, 2, "07:53", "07:55", 2, "6"),
            CatalogStop("MMCT", "Mumbai Central", "Maharashtra", 1384, 2, "08:35", None, 0, "1"),
        ),
    ),
    CatalogTrain(
        train_number="12951",
        train_name="New Delhi Tejas Rajdhani Express",
        train_type="Rajdhani",
        runs_on=ALL_DAYS,
        corridor="Mumbai–Delhi (WR)",
        avg_recovery_per_100km=3.6,
        congestion_index=0.44,
        aliases=("delhi rajdhani", "mumbai to delhi rajdhani", "12951 rajdhani"),
        stops=(
            CatalogStop("MMCT", "Mumbai Central", "Maharashtra", 0, 1, None, "17:00", 0, "1"),
            CatalogStop("BVI", "Borivali", "Maharashtra", 30, 1, "17:22", "17:24", 2, "7"),
            CatalogStop("ST", "Surat", "Gujarat", 263, 1, "19:43", "19:48", 5, "2"),
            CatalogStop("BRC", "Vadodara Jn", "Gujarat", 392, 1, "21:06", "21:16", 10, "2"),
            CatalogStop("RTM", "Ratlam Jn", "Madhya Pradesh", 653, 2, "00:25", "00:28", 3, "5"),
            CatalogStop("KOTA", "Kota Jn", "Rajasthan", 920, 2, "03:15", "03:25", 10, "2"),
            CatalogStop("NDLS", "New Delhi", "Delhi", 1384, 2, "08:32", None, 0, "3"),
        ),
    ),
    CatalogTrain(
        train_number="12301",
        train_name="Howrah Rajdhani Express",
        train_type="Rajdhani",
        runs_on=("Mon", "Tue", "Wed", "Thu", "Fri", "Sat"),
        corridor="Howrah–Delhi (ER/NCR)",
        avg_recovery_per_100km=2.9,
        congestion_index=0.68,
        aliases=("howrah rajdhani", "kolkata rajdhani", "kolkata to delhi"),
        stops=(
            CatalogStop("HWH", "Howrah Jn", "West Bengal", 0, 1, None, "16:50", 0, "9"),
            CatalogStop("ASN", "Asansol Jn", "West Bengal", 200, 1, "19:03", "19:05", 2, "5"),
            CatalogStop("DHN", "Dhanbad Jn", "Jharkhand", 259, 1, "19:50", "19:55", 5, "2"),
            CatalogStop("PNME", "Parasnath", "Jharkhand", 307, 1, "20:28", "20:30", 2, "3"),
            CatalogStop("GAYA", "Gaya Jn", "Bihar", 458, 1, "22:30", "22:33", 3, "1"),
            CatalogStop("DDU", "Pt DD Upadhyaya Jn", "Uttar Pradesh", 662, 2, "01:02", "01:12", 10, "6"),
            CatalogStop("PRYJ", "Prayagraj Jn", "Uttar Pradesh", 815, 2, "02:43", "02:45", 2, "4"),
            CatalogStop("CNB", "Kanpur Central", "Uttar Pradesh", 1010, 2, "04:50", "04:55", 5, "1"),
            CatalogStop("NDLS", "New Delhi", "Delhi", 1447, 2, "10:05", None, 0, "14"),
        ),
    ),
    CatalogTrain(
        train_number="22436",
        train_name="Vande Bharat Express",
        train_type="Vande Bharat",
        runs_on=("Tue", "Wed", "Fri", "Sat", "Sun"),
        corridor="Delhi–Varanasi (NR)",
        avg_recovery_per_100km=4.5,
        congestion_index=0.35,
        aliases=("vande bharat", "varanasi vande bharat", "delhi to varanasi"),
        stops=(
            CatalogStop("NDLS", "New Delhi", "Delhi", 0, 1, None, "06:00", 0, "16"),
            CatalogStop("CNB", "Kanpur Central", "Uttar Pradesh", 440, 1, "10:08", "10:10", 2, "1"),
            CatalogStop("PRYJ", "Prayagraj Jn", "Uttar Pradesh", 635, 1, "12:08", "12:10", 2, "6"),
            CatalogStop("BSB", "Varanasi Jn", "Uttar Pradesh", 759, 1, "14:00", None, 0, "1"),
        ),
    ),
    CatalogTrain(
        train_number="12002",
        train_name="Rani Kamalapati Shatabdi Express",
        train_type="Shatabdi",
        runs_on=ALL_DAYS,
        corridor="Delhi–Bhopal (NCR/WCR)",
        avg_recovery_per_100km=4.2,
        congestion_index=0.39,
        aliases=("bhopal shatabdi", "shatabdi", "delhi to bhopal", "agra shatabdi"),
        stops=(
            CatalogStop("NDLS", "New Delhi", "Delhi", 0, 1, None, "06:00", 0, "1"),
            CatalogStop("MTJ", "Mathura Jn", "Uttar Pradesh", 141, 1, "07:19", "07:20", 1, "2"),
            CatalogStop("AGC", "Agra Cantt", "Uttar Pradesh", 195, 1, "07:50", "07:55", 5, "1"),
            CatalogStop("GWL", "Gwalior Jn", "Madhya Pradesh", 313, 1, "09:20", "09:25", 5, "1"),
            CatalogStop("VGLJ", "Virangana Lakshmibai Jhansi", "Uttar Pradesh", 411, 1, "10:45", "10:53", 8, "1"),
            CatalogStop("BPL", "Bhopal Jn", "Madhya Pradesh", 701, 1, "14:07", "14:15", 8, "1"),
            CatalogStop("RKMP", "Rani Kamalapati", "Madhya Pradesh", 708, 1, "14:40", None, 0, "2"),
        ),
    ),
    CatalogTrain(
        train_number="12622",
        train_name="Tamil Nadu Express",
        train_type="Superfast",
        runs_on=ALL_DAYS,
        corridor="Delhi–Chennai (GT Route)",
        avg_recovery_per_100km=2.4,
        congestion_index=0.61,
        aliases=("tamil nadu express", "tn express", "delhi to chennai"),
        stops=(
            CatalogStop("NDLS", "New Delhi", "Delhi", 0, 1, None, "21:05", 0, "5"),
            CatalogStop("AGC", "Agra Cantt", "Uttar Pradesh", 195, 1, "23:25", "23:30", 5, "2"),
            CatalogStop("GWL", "Gwalior Jn", "Madhya Pradesh", 313, 2, "01:05", "01:07", 2, "2"),
            CatalogStop("VGLJ", "Virangana Lakshmibai Jhansi", "Uttar Pradesh", 411, 2, "02:32", "02:40", 8, "4"),
            CatalogStop("BPL", "Bhopal Jn", "Madhya Pradesh", 701, 2, "06:40", "06:50", 10, "2"),
            CatalogStop("NGP", "Nagpur Jn", "Maharashtra", 1091, 2, "12:55", "13:00", 5, "1"),
            CatalogStop("BPQ", "Balharshah", "Maharashtra", 1300, 2, "16:25", "16:30", 5, "1"),
            CatalogStop("WL", "Warangal", "Telangana", 1545, 2, "19:58", "20:00", 2, "1"),
            CatalogStop("BZA", "Vijayawada Jn", "Andhra Pradesh", 1752, 2, "23:30", "23:40", 10, "6"),
            CatalogStop("MAS", "MGR Chennai Central", "Tamil Nadu", 2182, 3, "06:35", None, 0, "5"),
        ),
    ),
    CatalogTrain(
        train_number="12840",
        train_name="Chennai–Howrah Mail",
        train_type="Superfast",
        runs_on=ALL_DAYS,
        corridor="East Coast (SR/SCR/SER)",
        avg_recovery_per_100km=2.1,
        congestion_index=0.66,
        aliases=("howrah mail", "chennai howrah mail", "chennai to kolkata"),
        stops=(
            CatalogStop("MAS", "MGR Chennai Central", "Tamil Nadu", 0, 1, None, "19:00", 0, "7"),
            CatalogStop("BZA", "Vijayawada Jn", "Andhra Pradesh", 431, 2, "01:40", "01:50", 10, "1"),
            CatalogStop("VSKP", "Visakhapatnam", "Andhra Pradesh", 781, 2, "08:40", "09:00", 20, "1"),
            CatalogStop("BAM", "Brahmapur", "Odisha", 1061, 2, "13:05", "13:10", 5, "2"),
            CatalogStop("BBS", "Bhubaneswar", "Odisha", 1227, 2, "15:40", "15:45", 5, "1"),
            CatalogStop("CTC", "Cuttack", "Odisha", 1255, 2, "16:15", "16:20", 5, "1"),
            CatalogStop("KGP", "Kharagpur Jn", "West Bengal", 1546, 2, "20:55", "21:00", 5, "4"),
            CatalogStop("HWH", "Howrah Jn", "West Bengal", 1662, 2, "23:15", None, 0, "18"),
        ),
    ),
    CatalogTrain(
        train_number="12724",
        train_name="Telangana Express",
        train_type="Superfast",
        runs_on=ALL_DAYS,
        corridor="Delhi–Hyderabad (GT/SCR)",
        avg_recovery_per_100km=2.6,
        congestion_index=0.58,
        aliases=("telangana express", "hyderabad express", "delhi to hyderabad"),
        stops=(
            CatalogStop("NDLS", "New Delhi", "Delhi", 0, 1, None, "16:00", 0, "7"),
            CatalogStop("MTJ", "Mathura Jn", "Uttar Pradesh", 141, 1, "17:26", "17:28", 2, "1"),
            CatalogStop("AGC", "Agra Cantt", "Uttar Pradesh", 195, 1, "18:05", "18:10", 5, "2"),
            CatalogStop("GWL", "Gwalior Jn", "Madhya Pradesh", 313, 1, "19:45", "19:47", 2, "2"),
            CatalogStop("VGLJ", "Virangana Lakshmibai Jhansi", "Uttar Pradesh", 411, 1, "21:05", "21:13", 8, "3"),
            CatalogStop("BPL", "Bhopal Jn", "Madhya Pradesh", 701, 2, "01:15", "01:25", 10, "1"),
            CatalogStop("NGP", "Nagpur Jn", "Maharashtra", 1091, 2, "07:20", "07:25", 5, "2"),
            CatalogStop("BPQ", "Balharshah", "Maharashtra", 1300, 2, "10:50", "10:55", 5, "2"),
            CatalogStop("KZJ", "Kazipet Jn", "Telangana", 1534, 2, "14:25", "14:27", 2, "1"),
            CatalogStop("SC", "Secunderabad Jn", "Telangana", 1666, 2, "16:40", "16:50", 10, "1"),
            CatalogStop("HYB", "Hyderabad Deccan", "Telangana", 1676, 2, "17:15", None, 0, "4"),
        ),
    ),
)

TRAIN_BY_NUMBER: dict[str, CatalogTrain] = {t.train_number: t for t in CATALOG_TRAINS}


def search_catalog(query: str, limit: int = 10) -> list[CatalogTrain]:
    """Weighted substring/token search over train numbers, names, stations, and aliases."""
    cleaned = query.strip().lower()
    if not cleaned:
        return list(CATALOG_TRAINS[:limit])

    tokens = [tok for tok in cleaned.split() if tok not in {"express", "train", "the", "is", "to", "from", "of"}]
    scored: list[tuple[int, CatalogTrain]] = []

    for train in CATALOG_TRAINS:
        score = 0
        if train.train_number == cleaned:
            score += 200
        elif cleaned in train.train_number:
            score += 120

        name_l = train.train_name.lower()
        type_l = train.train_type.lower()
        alias_blob = " ".join(train.aliases).lower()
        station_blob = " ".join(f"{s.station_code} {s.station_name} {s.state}" for s in train.stops).lower()

        if cleaned in name_l:
            score += 90
        if cleaned in alias_blob:
            score += 80
        if cleaned in type_l:
            score += 60
        if cleaned in station_blob:
            score += 50

        for tok in tokens:
            if tok == train.train_number:
                score += 150
            if tok in name_l:
                score += 35
            if tok in alias_blob:
                score += 30
            if tok in type_l:
                score += 25
            if tok in station_blob:
                score += 18

        if score > 0:
            scored.append((score, train))

    scored.sort(key=lambda item: (-item[0], item[1].train_number))
    return [train for _, train in scored[:limit]]
