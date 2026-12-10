import importlib.util
from pathlib import Path

import pandas as pd


def _make_results_module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "make_results.py"
    spec = importlib.util.spec_from_file_location("make_results", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_merge_existing_eval_preserves_missing_models_and_prefers_current_rows():
    make_results = _make_results_module()
    previous = pd.DataFrame([
        ["cpbench101", "item-1", "haiku", "zero_shot", 2027, "final", "test", False],
        ["cpbench101", "item-2", "sonnet", "zero_shot", 2027, "final", "test", True],
    ], columns=["benchmark", "instance_id", "model", "pipeline", "seed", "side", "split", "answer_correct"])
    current = pd.DataFrame([
        ["cpbench101", "item-1", "haiku", "zero_shot", 2027, "final", "test", True],
        ["cpbench101", "item-3", "gemma4", "zero_shot", 2027, "final", "test", True],
    ], columns=previous.columns)

    merged = make_results.merge_existing_eval(current, previous)

    assert set(merged.model) == {"haiku", "sonnet", "gemma4"}
    assert len(merged[merged.instance_id == "item-1"]) == 1
    assert bool(merged.loc[merged.instance_id == "item-1", "answer_correct"].iloc[0])


def test_merge_existing_eval_excludes_prior_dev_rows_unless_requested():
    make_results = _make_results_module()
    previous = pd.DataFrame([
        ["cpbench101", "dev-item", "haiku", "zero_shot", 2027, "final", "dev"],
        ["cpbench101", "test-item", "haiku", "zero_shot", 2027, "final", "test"],
    ], columns=["benchmark", "instance_id", "model", "pipeline", "seed", "side", "split"])
    current = pd.DataFrame(columns=previous.columns)

    default = make_results.merge_existing_eval(current, previous)
    with_dev = make_results.merge_existing_eval(current, previous, include_dev=True)

    assert set(default.instance_id) == {"test-item"}
    assert set(with_dev.instance_id) == {"dev-item", "test-item"}
