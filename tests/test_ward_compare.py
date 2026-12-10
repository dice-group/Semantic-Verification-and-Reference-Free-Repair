import importlib.util
from pathlib import Path

import pandas as pd
import pytest
from scipy.stats import binomtest


def _ward_compare_module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "ward_compare.py"
    spec = importlib.util.spec_from_file_location("ward_compare", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _ward_row(model, e0, n=10):
    return {
        "benchmark": "cpbench101", "model": model, "method": "ward_select", "n": n,
        "E0": e0, "Sem": e0, "SCR": 0.1, "inconclusive": 0, "W2R_true": 1,
        "W2R_spurious": 0, "R2W": 0, "S2notS": 0, "notS2S": 1,
        "usd_per_item": 0.1, "calls_per_item": 1.0,
    }


def test_ward_compare_adds_models_and_rebuilds_pooled_rows():
    compare = _ward_compare_module()
    previous = pd.DataFrame([
        _ward_row("haiku", 0.4),
        _ward_row("sonnet", 0.6),
        {**_ward_row("pooled", 0.5), "n": 20},
    ])
    current = pd.DataFrame([_ward_row("haiku", 0.5), _ward_row("gemma4", 0.8)])

    merged = compare.merge_ward_results(current, previous)
    models = merged[merged.model != "pooled"]
    pooled = merged[merged.model == "pooled"].iloc[0]

    assert set(models.model) == {"haiku", "sonnet", "gemma4"}
    assert models.model.value_counts().max() == 1
    assert models.loc[models.model == "haiku", "E0"].iloc[0] == 0.5
    assert pooled.E0 == pytest.approx((0.5 + 0.6 + 0.8) / 3)
    assert pooled.n == 30


def test_mcnemar_results_add_new_model_counts_to_existing_aggregate():
    compare = _ward_compare_module()
    previous = pd.DataFrame([{
        "method": "ward_select", "vs": "zero_shot", "benchmark": "cpbench101",
        "n": 60, "sem_wins": 8, "sem_losses": 0, "mcnemar_p": binomtest(8, 8).pvalue,
    }])
    current = pd.DataFrame([{
        "method": "ward_select", "vs": "zero_shot", "benchmark": "cpbench101",
        "n": 30, "sem_wins": 2, "sem_losses": 1, "mcnemar_p": binomtest(2, 3).pvalue,
    }])

    merged = compare.merge_mcnemar_results(current, previous)
    row = merged.iloc[0]

    assert row.n == 90
    assert row.sem_wins == 10
    assert row.sem_losses == 1
    assert row.mcnemar_p == pytest.approx(binomtest(10, 11).pvalue)
