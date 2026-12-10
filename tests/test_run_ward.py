import importlib.util
from pathlib import Path


def _run_ward_module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "run_ward.py"
    spec = importlib.util.spec_from_file_location("run_ward", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_qwen_uses_only_own_ward_routes():
    run_ward = _run_ward_module()

    assert [name for name, _, _ in run_ward.pool_routes("qwen38", "zs")] == ["R1", "R1b"]
    assert [name for name, _, _ in run_ward.pool_routes("qwen38", "same")] == ["D1", "L1", "R1b"]
    assert [name for name, _, _ in run_ward.pool_routes("qwen38", "cross")] == ["D1", "R1b"]


def test_gemma_uses_only_own_ward_routes():
    run_ward = _run_ward_module()

    assert [name for name, _, _ in run_ward.pool_routes("gemma4", "zs")] == ["R1", "R1b"]
    assert [name for name, _, _ in run_ward.pool_routes("gemma4", "same")] == ["D1", "L1", "R1b"]
    assert [name for name, _, _ in run_ward.pool_routes("gemma4", "cross")] == ["D1", "R1b"]


def test_gateway_haiku_uses_own_routes_and_gateway_sonnet_adjudicator():
    run_ward = _run_ward_module()

    assert [name for name, _, _ in run_ward.pool_routes("haiku55", "zs")] == ["R1", "R1b"]
    assert run_ward.ward_config_for("haiku55")["adjudicator"]["model"] == "sonnet55"


def test_preregistered_models_keep_cross_model_ward_routes():
    run_ward = _run_ward_module()

    assert [name for name, _, _ in run_ward.pool_routes("haiku", "zs")] == ["R1", "R1b", "R4"]


def test_qwen_uses_gateway_sonnet_as_ward_adjudicator_only():
    run_ward = _run_ward_module()

    assert run_ward.ward_config_for("qwen38")["adjudicator"]["model"] == "sonnet55"
    assert run_ward.ward_config_for("qwen38_gateway")["adjudicator"]["model"] == "sonnet55"
    assert run_ward.ward_config_for("gemma4")["adjudicator"]["model"] == "sonnet55"
    assert run_ward.ward_config_for("haiku")["adjudicator"]["model"] == "sonnet"
