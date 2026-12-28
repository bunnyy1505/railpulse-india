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
from app.services.delay_features import FEATURE_NAMES, build_features, ridge_minutes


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


def load_dataset_from_db(db_path: Path) -> tuple[list[list[float]], list[float], list[str]]:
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
        WHERE lower(data_source) NOT LIKE 'demo%'
        ORDER BY journey_date, id
        """
    ).fetchall()
    conn.close()

    finals = {}
    for row in rows:
        if row["run_state"] == "ARRIVED":
            key = row["train_number"], row["journey_date"]
            finals[key] = max(0.0, float(row["delay_minutes"]))

    X, y, dates = [], [], []
    for row in rows:
        key = row["train_number"], row["journey_date"]
        if key not in finals or row["run_state"] != "IN_TRANSIT":
            continue
        train = TRAIN_BY_NUMBER.get(row["train_number"])
        features = build_features(
            row["delay_minutes"], row["total_distance_km"] - row["distance_covered_km"],
            train.congestion_index if train else 0.55, row["hour_of_day"], row["month"], row["train_type"],
        )
        X.append([features[k] for k in FEATURE_NAMES])
        y.append(finals[key])
        dates.append(row["journey_date"])
    return X, y, dates


def date_split(dates: list[str]) -> int:
    """Hold out later service dates so a trip never appears in both sets."""
    days = sorted(set(dates))
    if len(days) < 2:
        raise SystemExit("Need completed trips on at least two distinct service dates.")
    cutoff = days[int(len(days) * 0.8)]
    return dates.index(cutoff)


def evaluate(X: list[list[float]], y: list[float], intercept: float, weights: dict[str, float]) -> dict[str, float]:
    preds = [ridge_minutes(dict(zip(FEATURE_NAMES, row)), intercept, weights) for row in X]
    n = len(y)
    mae = sum(abs(p - t) for p, t in zip(preds, y)) / n
    rmse = math.sqrt(sum((p - t) ** 2 for p, t in zip(preds, y)) / n)
    mean_y = sum(y) / n
    ss_tot = sum((t - mean_y) ** 2 for t in y)
    ss_res = sum((t - p) ** 2 for p, t in zip(preds, y))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-9 else 0.0
    return {"baseline_mae": round(sum(abs(round(row[0]) - t) for row, t in zip(X, y)) / n, 3),
            "mae": round(mae, 3), "rmse": round(rmse, 3), "r2": round(r2, 4)}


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
        if args.samples < 2:
            parser.error("--samples must be at least 2")
        X, y = generate_bootstrap_dataset(samples=args.samples)
        source_label = f"synthetic-bootstrap-n{len(y)}"
    else:
        X, y, dates = load_dataset_from_db(args.from_db)
        if len(X) < 30:
            raise SystemExit(
                f"Need at least 30 paired en-route -> arrived snapshots in {args.from_db}, found {len(X)}. "
                "Collect more data or run with --bootstrap first."
            )
        source_label = f"telemetry-db-n{len(y)}"

    split = int(len(X) * 0.8) if args.bootstrap else date_split(dates)
    X_train, y_train = X[:split], y[:split]
    X_val, y_val = X[split:], y[split:]

    intercept, weights = fit_ridge(X_train, y_train, l2_alpha=args.alpha)
    intercept = round(intercept, 5)
    coefficients = {key: round(value, 5) for key, value in zip(FEATURE_NAMES, weights)}
    metrics = evaluate(X_val, y_val, intercept, coefficients)

    artifact = {
        "version": "trained-ridge-v2-" + ("synthetic" if args.bootstrap else "telemetry"),
        "train_samples": split,
        "validation_samples": len(y_val),
        "trained_from": source_label,
        "alpha": args.alpha,
        "intercept": round(intercept, 5),
        "weights": coefficients,
        "residual_std": round(max(3.5, metrics["rmse"]), 3),
        "metrics": metrics,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    print(f"Saved model to {args.output}")
    print(f"Validation metrics: MAE={metrics['mae']} min | RMSE={metrics['rmse']} min | R2={metrics['r2']}")


if __name__ == "__main__":
    main()
