"""Compare delay models on the same later journeys without changing the running model."""

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.services.delay_features import FEATURE_NAMES, ridge_minutes
from app.services.telemetry import STORE_ERRORS
from scripts.train_delay_model import date_split, fit_ridge, generate_bootstrap_dataset, load_dataset_from_db


def metrics(predictions, targets):
    errors = sorted(abs(max(0, round(p)) - y) for p, y in zip(predictions, targets, strict=True))
    n = len(errors)
    return {
        "mae_minutes": round(sum(errors) / n, 3),
        "rmse_minutes": round(math.sqrt(sum(e**2 for e in errors) / n), 3),
        "p90_absolute_error_minutes": round(errors[math.ceil(.90 * n) - 1], 3),
        "within_10_minutes_pct": round(100 * sum(e <= 10 for e in errors) / n, 2),
    }


def compare(X, y, dates=None, trees=False):
    if len(y) < 30:
        raise ValueError("Collect at least 30 paired observations first.")
    split = int(.8 * len(y)) if dates is None else date_split(dates)
    train, test = X[:split], X[split:]
    target, actual = y[:split], y[split:]
    bias, weights = fit_ridge(train, target)
    coefficients = {name: round(value, 5) for name, value in zip(FEATURE_NAMES, weights)}
    scores = {
        "unchanged_delay": metrics([row[0] for row in test], actual),
        "ridge": metrics([ridge_minutes(dict(zip(FEATURE_NAMES, row)), round(bias, 5), coefficients)
                          for row in test], actual),
    }
    if trees:
        import numpy as np
        from lightgbm import LGBMRegressor
        from xgboost import XGBRegressor

        params = dict(n_estimators=100, max_depth=4, learning_rate=.06, random_state=42, n_jobs=1)
        for name, model in (("xgboost", XGBRegressor(**params)),
                            ("lightgbm", LGBMRegressor(**params, verbosity=-1, num_leaves=15))):
            model.fit(np.asarray(train), np.asarray(target))
            predictions = (model.booster_.predict(np.asarray(test), num_threads=1)
                           if name == "lightgbm" else model.predict(np.asarray(test)))
            scores[name] = metrics([float(p) for p in predictions], actual)
    return {
        "dataset": "synthetic" if dates is None else "provider observations",
        "train_samples": split, "validation_samples": len(test),
        "first_validation_date": dates[split] if dates is not None else None,
        "models": scores,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    data = parser.add_mutually_exclusive_group(required=True)
    data.add_argument("--bootstrap", action="store_true")
    data.add_argument("--from-store", action="store_true")
    parser.add_argument("--trees", action="store_true", help="Requires requirements-ml.txt")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.bootstrap:
        X, y = generate_bootstrap_dataset()
        dates = None
    else:
        settings = Settings()
        try:
            X, y, dates = load_dataset_from_db(settings.telemetry_db_path, settings.telemetry_database_url)
        except STORE_ERRORS:
            parser.error("Could not read the configured store.")
    try:
        report = json.dumps(compare(X, y, dates, args.trees), indent=2, allow_nan=False)
    except ImportError:
        parser.error("Install requirements-ml.txt to run the tree models.")
    except ValueError as error:
        parser.error(str(error))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(report + "\n")
    print(report)


if __name__ == "__main__":
    main()
