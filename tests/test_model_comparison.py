import pytest

from scripts.compare_models import compare
from scripts.train_delay_model import generate_bootstrap_dataset


def test_ridge_validation_and_baseline():
    report = compare(*generate_bootstrap_dataset())
    assert report["dataset"] == "synthetic"
    assert report["models"]["ridge"]["mae_minutes"] == 5.297
    assert report["models"]["unchanged_delay"]["mae_minutes"] == 12.061


def test_holdout_keeps_whole_dates_together():
    X, y = generate_bootstrap_dataset(60)
    report = compare(X, y, ["2026-01-01"] * 40 + ["2026-01-02"] * 20)
    assert report["validation_samples"] == 20
    assert report["first_validation_date"] == "2026-01-02"
    with pytest.raises(ValueError):
        compare(X[:12], y[:12])
