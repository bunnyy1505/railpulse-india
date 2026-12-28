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


def build_features(delay: float, remaining_km: float, congestion: float,
                   hour: int, month: int, train_type: str) -> dict[str, float]:
    winter_night = (hour >= 22 or hour <= 7) and month in {11, 12, 1, 2}
    return {
        "current_delay_min": max(0.0, float(delay)),
        "remaining_100km": max(0.0, remaining_km / 100.0),
        "congestion_index": congestion,
        "is_night_or_fog": 1.0 if winter_night else (0.4 if hour >= 23 or hour <= 5 else 0.0),
        "is_peak_hour": float(7 <= hour <= 10 or 17 <= hour <= 21),
        "priority_score": priority_score_for_type(train_type),
    }


def ridge_minutes(features: dict[str, float], intercept: float, weights: dict[str, float]) -> int:
    """Ridge learns net delay including recovery. Apply no second recovery discount."""
    return max(0, round(intercept + sum(weights[k] * features[k] for k in FEATURE_NAMES)))
