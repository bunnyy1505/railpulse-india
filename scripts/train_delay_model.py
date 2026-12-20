"""Train a lightweight Ridge Regression delay-forecast model for RailPulse India.

Runs with zero external ML dependencies (pure Python linear algebra) so any AI
engineer can bootstrap immediately, then retrain directly from live SQLite telemetry
collected by the web app:

    python scripts/train_delay_model.py --bootstrap
    python scripts/train_delay_model.py --from-db data/telemetry.db
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.data.trains_catalog import TRAIN_BY_NUMBER
from app.services.delay_features import FEATURE_NAMES, priority_score_for_type


def solve_linear_system(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting."""
    n = len(rhs)
    aug = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]

    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        aug[col], aug[pivot] = aug[pivot], aug[col]
        denom = aug[col][col]
        if abs(denom) < 1e-12:
            denom = 1e-12
        for j in range(col, n + 1):
            aug[col][j] /= denom
        for row in range(n):
            if row == col:
                continue
            factor = aug[row][col]
            for j in range(col, n + 1):
                aug[row][j] -= factor * aug[col][j]
    return [aug[i][n] for i in range(n)]


def fit_ridge(X: list[list[float]], y: list[float], l2_alpha: float = 1.0) -> tuple[float, list[float]]:
    """Fit y = b + w.x with L2 regularization on w (intercept unregularized)."""
    n_samples = len(X)
    n_features = len(X[0])
    # Augment with leading 1.0 for intercept
    dim = n_features + 1
    xtx = [[0.0] * dim for _ in range(dim)]
    xty = [0.0] * dim

    for row, target in zip(X, y):
        aug = [1.0] + row
        for i in range(dim):
            xty[i] += aug[i] * target
            ai = aug[i]
            for j in range(dim):
                xtx[i][j] += ai * aug[j]

    for i in range(1, dim):
        xtx[i][i] += l2_alpha

    params = solve_linear_system(xtx, xty)
    return params[0], params[1:]


def generate_bootstrap_dataset(samples: int = 1200, seed: int = 42) -> tuple[list[list[float]], list[float]]:
    """Synthetic Indian Railways corridor delay data for initial model bootstrapping."""
    rng = random.Random(seed)
    X: list[list[float]] = []
    y: list[float] = []

    for _ in range(samples):
        cur_delay = max(0.0, rng.gauss(22.0, 20.0))
        rem_100km = rng.uniform(0.5, 18.0)
        congestion = rng.uniform(0.25, 0.85)
        is_night_fog = 1.0 if rng.random() < 0.25 else (0.4 if rng.random() < 0.35 else 0.0)
        is_peak = 1.0 if rng.random() < 0.35 else 0.0
        priority = rng.choice([0.3, 0.55, 0.85, 1.0])

        noise = rng.gauss(0.0, 6.5)
        final_delay = max(
            0.0,
            2.0
            + 0.90 * cur_delay
            + 0.72 * rem_100km
            + 9.5 * congestion
            + 5.2 * is_night_fog
            + 2.8 * is_peak
            - 4.8 * priority
            + noise,
        )
        X.append([cur_delay, rem_100km, congestion, is_night_fog, is_peak, priority])
        y.append(final_delay)

    return X, y


def load_dataset_from_db(db_path: Path) -> tuple[list[list[float]], list[float]]:
    """Pair intermediate snapshots with the final observed delay for each (train, journey_date)."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Telemetry DB not found at {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT train_number, train_type, journey_date, run_state, delay_minutes,
               distance_covered_km, total_distance_km, hour_of_day, month
        FROM status_snapshots
        ORDER BY id ASC
        """
    ).fetchall()
    conn.close()

    finals: dict[tuple[str, str], float] = {}
    for r in rows:
        key = (r["train_number"], r["journey_date"])
        if r["run_state"] == "ARRIVED" or r["distance_covered_km"] >= 0.97 * max(1.0, r["total_distance_km"]):
            finals[key] = float(r["delay_minutes"])

    X: list[list[float]] = []
    y: list[float] = []
    for r in rows:
        key = (r["train_number"], r["journey_date"])
        if key not in finals or r["run_state"] == "ARRIVED":
            continue
        catalog = TRAIN_BY_NUMBER.get(r["train_number"])
        congestion = catalog.congestion_index if catalog else 0.55
        rem_100km = max(0.0, (r["total_distance_km"] - r["distance_covered_km"]) / 100.0)
        hr = int(r["hour_of_day"])
        mo = int(r["month"])
        is_night_fog = 1.0 if (hr >= 22 or hr <= 7) and mo in {11, 12, 1, 2} else (0.4 if (hr >= 23 or hr <= 5) else 0.0)
        is_peak = 1.0 if (7 <= hr <= 10 or 17 <= hr <= 21) else 0.0
        X.append([
            float(r["delay_minutes"]),
            rem_100km,
            congestion,
            is_night_fog,
            is_peak,
            priority_score_for_type(r["train_type"]),
        ])
        y.append(finals[key])

    return X, y


def evaluate(X: list[list[float]], y: list[float], intercept: float, weights: list[float]) -> dict[str, float]:
    preds = [max(0.0, intercept + sum(w * x for w, x in zip(weights, row))) for row in X]
    n = len(y)
    mae = sum(abs(p - t) for p, t in zip(preds, y)) / n
    rmse = math.sqrt(sum((p - t) ** 2 for p, t in zip(preds, y)) / n)
    mean_y = sum(y) / n
    ss_tot = sum((t - mean_y) ** 2 for t in y)
    ss_res = sum((t - p) ** 2 for p, t in zip(preds, y))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-9 else 0.0
    return {"mae": round(mae, 3), "rmse": round(rmse, 3), "r2": round(r2, 4)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Train RailPulse India delay prediction model.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--bootstrap", action="store_true", help="Train from synthetic Indian Railways corridor data.")
    group.add_argument("--from-db", type=Path, help="Train from collected SQLite telemetry snapshots.")
    parser.add_argument("--output", type=Path, default=ROOT / "models" / "delay_model.json")
    parser.add_argument("--alpha", type=float, default=1.0, help="Ridge L2 regularization strength.")
    parser.add_argument("--samples", type=int, default=1200, help="Sample count for --bootstrap mode.")
    args = parser.parse_args()

    if args.bootstrap:
        X, y = generate_bootstrap_dataset(samples=args.samples)
        source_label = f"synthetic-bootstrap-n{len(y)}"
    else:
        X, y = load_dataset_from_db(args.from_db)
        if len(X) < 30:
            raise SystemExit(
                f"Need at least 30 paired en-route -> arrived snapshots in {args.from_db}, found {len(X)}. "
                "Collect more data or run with --bootstrap first."
            )
        source_label = f"telemetry-db-n{len(y)}"

    split = max(1, int(len(X) * 0.8))
    X_train, y_train = X[:split], y[:split]
    X_val, y_val = X[split:], y[split:]

    intercept, weights = fit_ridge(X_train, y_train, l2_alpha=args.alpha)
    metrics = evaluate(X_val, y_val, intercept, weights)

    artifact = {
        "version": "trained-ridge-v1",
        "trained_from": source_label,
        "alpha": args.alpha,
        "intercept": round(intercept, 5),
        "weights": {name: round(w, 5) for name, w in zip(FEATURE_NAMES, weights)},
        "residual_std": round(max(3.5, metrics["rmse"]), 3),
        "recovery_bonus_per_100km": 2.2,
        "metrics": metrics,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    print(f"Saved model to {args.output}")
    print(f"Validation metrics: MAE={metrics['mae']} min | RMSE={metrics['rmse']} min | R2={metrics['r2']}")


if __name__ == "__main__":
    main()
