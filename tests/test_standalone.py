import json

import pytest
from ctxbudgeter import ContextPack, ContextPolicy, PolicyViolationError
from typer.testing import CliRunner

from ctxbio import IntegrityError, compile_scientific, example_ledger
from ctxbio.bench import run_benchmark
from ctxbio.cli import app


def test_preserve_pack_policy():
    pack = ContextPack(
        model="local",
        policy=ContextPolicy(forbidden_sources=["ctxbio"], fail_on_policy_violation=True),
    )
    selected = compile_scientific(example_ledger(), token_budget=2000)
    with pytest.raises(PolicyViolationError):
        selected.compile_pack(pack)
    assert not pack.items


def test_detect_modified_payload(monkeypatch):
    selection = compile_scientific(example_ledger(), token_budget=2000)
    original = ContextPack.compile

    def change(pack, **kwargs):
        result = original(pack, **kwargs)
        result.included_items[0].content = "damaged"
        return result

    monkeypatch.setattr(ContextPack, "compile", change)
    with pytest.raises(IntegrityError, match="changed"):
        selection.compile_pack(ContextPack(model="local"))


def test_benchmark_detects_field_loss():
    def lossy(*args, **kwargs):
        res = compile_scientific(*args, **kwargs)
        return res.model_copy(
            update={"text": res.text.replace("wide confidence interval", "narrow")}
        )

    report = run_benchmark(lossy)
    assert not report["passed"]
    assert any("trial_fields" in case["failures"] for case in report["cases"])


def test_empty_output_is_not_a_passing_benchmark():
    def omit(*args, **kwargs):
        res = compile_scientific(*args, **kwargs)
        return res.model_copy(update={"text": "", "included": (), "used_tokens": 0})

    assert not run_benchmark(omit)["passed"]


def test_bench_and_demo():
    runner = CliRunner()
    demo = runner.invoke(app, ["demo"])
    assert demo.exit_code == 0 and "After     independent" in demo.stdout
    bench = runner.invoke(app, ["bench", "--json"])
    report = json.loads(bench.stdout)
    assert bench.exit_code == 0 and report["passed"]
    assert len(report["cases"]) == 24 and len(report["gates"]) == 6


@pytest.mark.parametrize("args", [[], ["compile"], ["example"], ["review"], ["demo"], ["bench"]])
def test_help(args):
    assert CliRunner().invoke(app, [*args, "--help"]).exit_code == 0
