"""MCP server that lets an existing research agent use a CTXBio ledger.

Run ``ctxbio mcp LEDGER --route agent``. Any MCP client can connect, including
Claude Code, Claude Desktop, LangGraph via ``langchain-mcp-adapters`` and
LlamaIndex via ``llama-index-tools-mcp``.

Trust model:
- The host fixes the route and the maximum budget when it starts the server.
  No tool takes a route, so an agent cannot widen its own permissions.
- Tools return only records authorized for that route, and the same
  manifest, scanner and review holds apply as for ``ctxbio compile``.
- There is no tool to resolve a review. Clearing or excluding a held claim is
  a researcher's decision, made with ``ctxbio resolve``.
- Writing tools are off unless the host enables them. An agent's proposed claim
  is always stored as ``unreviewed``, in a new checkpoint file. Nothing is overwritten.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .compiler import IntegrityError, _prepare, _render, compile_scientific
from .io import load_ledger, save_checkpoint
from .ledger import Ledger
from .schema import Claim, Protocol, Route


class Service:
    """The tool logic, independent of the MCP transport, so it can be tested directly."""

    def __init__(
        self,
        ledger: Path,
        *,
        route: Route,
        max_budget: int = 32_000,
        model: str = "claude-sonnet-4.6",
        state_dir: Path | None = None,
        allow_append: bool = False,
        allow_refresh: bool = False,
    ) -> None:
        self.state = load_ledger(ledger)
        self.route: Route = route
        self.max_budget = max_budget
        self.model = model
        self.state_dir = state_dir or ledger.parent / (ledger.stem + ".ctxbio")
        self.allow_append = allow_append
        self.allow_refresh = allow_refresh

    def _budget(self, token_budget: int) -> int:
        if token_budget <= 0:
            raise ValueError("token_budget must be positive")
        return min(token_budget, self.max_budget)

    def _persist(self) -> str:
        self.state_dir.mkdir(mode=0o700, exist_ok=True)
        number = len(list(self.state_dir.glob("*.checkpoint.json"))) + 1
        path = self.state_dir / f"{number:04d}.checkpoint.json"
        save_checkpoint(self.state, path)
        return path.name

    def compile_evidence(self, token_budget: int, manifest: bool = True) -> str:
        result = compile_scientific(
            self.state,
            token_budget=self._budget(token_budget),
            model=self.model,
            route=self.route,
            manifest=manifest,
        )
        return result.text

    def get_records(self, claim_ids: list[str], token_budget: int) -> str:
        """Return named records with the support and conflicts they need, nothing else."""
        plan = _prepare(self.state, self._budget(token_budget), 0, self.model, self.route)
        wanted = [k for k in dict.fromkeys(claim_ids) if k in plan.lines]
        unavailable = [k for k in dict.fromkeys(claim_ids) if k not in plan.lines]
        lines = []
        if wanted:
            focused = Ledger.model_construct(
                **{**self.state.__dict__, "protocol": _focus(self.state.protocol, wanted)}
            )
            try:
                lines.append(
                    compile_scientific(
                        focused,
                        token_budget=self._budget(token_budget),
                        model=self.model,
                        route=self.route,
                    ).text
                )
            except IntegrityError:
                unavailable += wanted
                wanted = []
        if unavailable:
            # Never explain why: the reason can reveal private records.
            lines.append(json.dumps({"ctxbio_unavailable": sorted(set(unavailable))}))
        return "\n".join(x for x in lines if x)

    def review_status(self) -> dict[str, Any]:
        index = self.state.index()
        visible = {k for k, c in index.items() if self.route in c.routes}
        pending = [t.claim_id for t in self.state.review_queue() if t.claim_id in visible]
        coverage = self.state.coverage()
        return {
            "records_visible_to_this_route": len(visible),
            "pending_review": pending,
            "excluded_after_review": [k for k in self.state.excluded() if k in visible],
            "sources_never_confirmed": sorted(
                k for k, v in coverage.items() if k in visible and not v["sources_found"]
            )
            if self.state.checks
            else "never refreshed",
            "note": "Held records need a researcher. Agents cannot resolve reviews.",
        }

    def negative_results(self, approach_id: str | None = None) -> str:
        held = self.state.held()
        rows = [
            _render(c, set(), ())
            for c in self.state.negatives(approach_id)
            if self.route in c.routes and c.claim_id not in held
        ]
        return "\n".join(rows)

    def propose_claim(self, claim: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_append:
            raise PermissionError("the host has not enabled proposals (--allow-append)")
        data = {**claim, "evidence_status": "unreviewed", "required": False}
        data.setdefault("routes", ["local"])
        draft = Claim.model_validate(data)
        self.state = self.state.append(draft)
        return {
            "stored": draft.claim_id,
            "evidence_status": "unreviewed",
            "checkpoint": self._persist(),
        }

    def refresh_sources(self) -> dict[str, Any]:
        if not self.allow_refresh:
            raise PermissionError("the host has not enabled refresh (--allow-refresh)")
        from .sources import refresh

        self.state, report = refresh(self.state)
        return {
            "notices_added": report.notices_added,
            "flagged": report.flagged,
            "failures": list(report.failures),
            "pending_review": len(self.state.review_queue()),
            "checkpoint": self._persist(),
        }


def _focus(protocol: Protocol, keys: list[str]) -> Protocol:
    # Require the named records and score nothing else, so only their bundles return.
    return protocol.model_copy(update={"required_ids": tuple(keys), "risk_weight": 0.0})


INSTRUCTIONS = """CTXBio gives you structured scientific evidence for one research ledger.
Call compile_evidence first. Every line is one record with its population,
uncertainty and limitations. Keep those qualifiers when you reason or write.
A ctxbio_manifest line means the selection is incomplete. Fetch omitted records
with get_records before you conclude anything about all the evidence.
A ctxbio_comparison line gives a pooled estimate computed from every sendable
study. Prefer it to pooling the subset you can see. Records that share a cohort
are not independent. Check negative_results before retrying an approach."""


def build_server(service: Service) -> Any:
    """Wrap a Service in an MCP server. Needs ``pip install "ctxbio[mcp]"``."""
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    server = MCPServer("ctxbio", instructions=INSTRUCTIONS)
    read = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    @server.tool(annotations=read)
    def compile_evidence(token_budget: int = 8000, manifest: bool = True) -> str:
        """Return the evidence authorized for this agent as JSON Lines within a token budget."""
        return service.compile_evidence(token_budget, manifest)

    @server.tool(annotations=read)
    def get_records(claim_ids: list[str], token_budget: int = 8000) -> str:
        """Return the named records plus the dependencies and conflicting records they need."""
        return service.get_records(claim_ids, token_budget)

    @server.tool(annotations=read)
    def review_status() -> dict[str, Any]:
        """Report records on hold, excluded records and sources no database has confirmed."""
        return service.review_status()

    @server.tool(annotations=read)
    def negative_results(approach_id: str | None = None) -> str:
        """List null, negative, failed or rejected results, optionally for one approach."""
        return service.negative_results(approach_id)

    if service.allow_append:

        @server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False))
        def propose_claim(claim: dict[str, Any]) -> dict[str, Any]:
            """Store a new claim as unreviewed in a new checkpoint. Fields follow ctxbio.Claim."""
            return service.propose_claim(claim)

    if service.allow_refresh:

        @server.tool(annotations=ToolAnnotations(read_only_hint=False, open_world_hint=True))
        def refresh_sources() -> dict[str, Any]:
            """Check Crossref, Europe PMC, PubMed and OpenAlex for retractions and corrections."""
            return service.refresh_sources()

    return server
