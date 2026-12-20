"""Zero-dependency shared feature definitions for delay prediction and model training."""

from __future__ import annotations

FEATURE_NAMES: tuple[str, ...] = (
    "current_delay_min",
    "remaining_100km",
    "congestion_index",
    "is_night_or_fog",
    "is_peak_hour",
    "priority_score",
)


def priority_score_for_type(train_type: str) -> float:
    kind = train_type.lower()
    if "vande bharat" in kind:
        return 1.0
    if "rajdhani" in kind or "shatabdi" in kind or "duronto" in kind:
        return 0.85
    if "superfast" in kind:
        return 0.55
    return 0.3
