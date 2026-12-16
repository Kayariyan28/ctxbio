"""The MCP server: host-fixed route, recoverable omissions, no agent-side resolution."""

import json
import sys

import pytest

from ctxbio import Claim, Ledger, Notice, Population, ResearchRun, save_checkpoint
from ctxbio.mcp_server import Service, build_server

mcp = pytest.importorskip("mcp")
from mcp.client import Client  # noqa: E402
from mcp.client.stdio import StdioServerParameters  # noqa: E402

RUN = ResearchRun(protocol_version="p", code_version="c")


def paper(key, routes=("agent",), **kw):
    return Claim(
        claim_id=key,
        source_id=f"10.5555/{key}",
        source_version=1,
        population=Population(sample_size=120),
        study_design="randomized_trial",
        outcome="mortality",
        uncertainty="95% CI 0.80 to 1.10",
        effect_size="RR 0.94",
        routes=routes,
        **kw,
    )


@pytest.fixture
def ledger_path(tmp_path):
    claims = (
        *(paper(f"s{i}") for i in range(10)),
        paper("private", routes=("local",)),
        paper("failed", result_direction="null"),
    )
    state = Ledger(claims=claims, run=RUN).update(
        Notice(source_id="10.5555/s9", change="retracted", reference="n1")
    )
    path = tmp_path / "ledger.checkpoint.json"
    save_checkpoint(state, path)
    return path


def test_service_respects_route_budget_and_holds(ledger_path):
    svc = Service(ledger_path, route="agent", max_budget=600)
    text = svc.compile_evidence(token_budget=100_000)
    manifest = json.loads(text.splitlines()[-1])["ctxbio_manifest"]
    assert "private" not in text and '"s9"' not in text
    assert manifest["withheld"] == {"pending_review": 1, "route_denied": 1}
    omitted = manifest["omitted_sendable"]
    assert omitted
    fetched = svc.get_records([omitted[0], "private", "s9", "missing"], token_budget=2000)
    rows = [json.loads(x) for x in fetched.splitlines()]
    assert [r["claim_id"] for r in rows if "claim_id" in r] == [omitted[0]]
    assert rows[-1] == {"ctxbio_unavailable": ["missing", "private", "s9"]}
    status = svc.review_status()
    assert status["pending_review"] == ["s9"] and "private" not in json.dumps(status)
    assert '"failed"' in svc.negative_results()


def test_writes_are_off_unless_enabled_and_always_unreviewed(ledger_path, tmp_path):
    with pytest.raises(PermissionError):
        Service(ledger_path, route="agent").propose_claim({})
    with pytest.raises(PermissionError):
        Service(ledger_path, route="agent").refresh_sources()
    svc = Service(ledger_path, route="agent", allow_append=True, state_dir=tmp_path / "s")
    data = paper("draft").model_dump(mode="json") | {
        "evidence_status": "reviewed",
        "required": True,
    }
    out = svc.propose_claim(data)
    assert out == {
        "stored": "draft",
        "evidence_status": "unreviewed",
        "checkpoint": "0001.checkpoint.json",
    }
    stored = svc.state.index()["draft"]
    assert stored.evidence_status == "unreviewed" and not stored.required
    assert (tmp_path / "s" / "0001.checkpoint.json").exists()


async def test_mcp_tools_in_process(ledger_path):
    server = build_server(Service(ledger_path, route="agent"))
    async with Client(server) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
        assert tools == {"compile_evidence", "get_records", "review_status", "negative_results"}
        assert "resolve" not in " ".join(tools)
        result = await client.call_tool("compile_evidence", {"token_budget": 4000})
        text = result.content[0].text
        assert '"s0"' in text and "private" not in text


async def test_mcp_over_stdio_like_a_real_agent(ledger_path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "ctxbio", "mcp", str(ledger_path), "--route", "agent", "--allow-append"],
    )
    async with Client(params) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
        assert "propose_claim" in tools and "refresh_sources" not in tools
        result = await client.call_tool("review_status", {})
        assert "s9" in result.content[0].text
