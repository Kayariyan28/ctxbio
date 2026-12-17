"""Command line for CTXBio."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer

from . import __version__

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="CTXBio · Preserve scientific evidence across agent handoffs.",
)


@app.callback(invoke_without_command=True)
def root(ctx: typer.Context, version: bool = typer.Option(False, "--version")) -> None:
    """Compile, review and replay scientific evidence."""
    if version:
        typer.echo("ctxbio " + __version__)
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())


@app.command("example")
def bio_example_cmd(
    retracted: bool = typer.Option(False, "--retracted", help="Apply a fictional retraction."),
) -> None:
    """Print the bundled synthetic ledger as JSON for local experimentation."""
    from . import example_ledger

    typer.echo(example_ledger(retracted=retracted).model_dump_json(indent=2, exclude_none=True))


@app.command("review")
def bio_review_cmd(
    ledger: Path = typer.Argument(..., help="Private ledger or CTXBio checkpoint."),
    watch: Path | None = typer.Option(None, "--watch", help="Local Retraction Watch CSV."),
    save: Path | None = typer.Option(None, "--save", help="New private checkpoint file."),
    fail_on_hold: bool = typer.Option(
        False, "--fail-on-hold", help="Exit 3 if a review is pending."
    ),
) -> None:
    """Print a private review queue for researchers. Keep this output outside model context."""
    import csv

    from . import load_ledger, save_checkpoint

    try:
        state = load_ledger(ledger, watch=watch)
        tasks = state.review_queue()
        if save is not None:
            save_checkpoint(state, save)
    except FileExistsError:
        typer.echo("Checkpoint already exists. Choose a new path.", err=True)
        raise typer.Exit(code=2) from None
    except (ValueError, OSError, csv.Error):
        typer.echo(
            "Cannot read CTXBio inputs or save checkpoint. Saving requires run metadata.", err=True
        )
        raise typer.Exit(code=2) from None
    typer.echo(
        json.dumps(
            {
                "claims": len(state.claims),
                "pending": len(tasks),
                "excluded": list(state.excluded()),
                "resolutions": len(state.resolutions),
                "unconfirmed_sources": sorted(
                    k for k, v in state.coverage().items() if not v["sources_found"]
                )
                if state.checks
                else "never refreshed",
                "negative_results": [c.claim_id for c in state.negatives()],
                "review_queue": [task.model_dump(mode="json") for task in tasks],
            },
            indent=2,
        )
    )
    if fail_on_hold and tasks:
        raise typer.Exit(code=3)


@app.command("compile")
def bio_compile_cmd(
    ledger: Path = typer.Argument(..., help="Private ledger or CTXBio checkpoint."),
    budget: int = typer.Option(..., "--budget", "-b"),
    reserve: int = typer.Option(0, "--reserve"),
    model: str = typer.Option("claude-sonnet-4.6", "--model", "-m"),
    route: str = typer.Option("local", "--route", help="local, external or agent"),
    watch: Path | None = typer.Option(None, "--watch", help="Local Retraction Watch CSV."),
    manifest: bool = typer.Option(
        False, "--manifest", help="Append a line naming omitted records and withheld counts."
    ),
) -> None:
    """Emit only authorized scientific JSON Lines. Input files remain unchanged."""
    import csv
    from typing import cast

    from ctxbudgeter import BudgetExceededError

    from . import IntegrityError, Route, compile_scientific, load_ledger

    try:
        state = load_ledger(ledger, watch=watch)
        result = compile_scientific(
            state,
            token_budget=budget,
            reserved_output_tokens=reserve,
            model=model,
            route=cast(Route, route),
            manifest=manifest,
        )
    except (BudgetExceededError, IntegrityError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except (ValueError, OSError, csv.Error):
        # Never echo validation details from a private ledger to a caller.
        typer.echo("Invalid CTXBio input, route, budget or notice file.", err=True)
        raise typer.Exit(code=2) from None
    sys.stdout.write(result.text)


@app.command("batches")
def bio_batches_cmd(
    ledger: Path = typer.Argument(..., help="Private ledger or CTXBio checkpoint."),
    out: Path = typer.Option(..., "--out", help="New directory for batch-NNN.jsonl files."),
    budget: int = typer.Option(..., "--budget", "-b"),
    reserve: int = typer.Option(0, "--reserve"),
    model: str = typer.Option("claude-sonnet-4.6", "--model", "-m"),
    route: str = typer.Option("local", "--route", help="local, external or agent"),
    skip_unavailable: bool = typer.Option(
        False, "--skip-unavailable", help="Cover every record that can travel; report the rest."
    ),
) -> None:
    """Write a complete review as numbered batches. Prints a private summary."""
    from typing import cast

    from ctxbudgeter import BudgetExceededError

    from . import IntegrityError, Route, compile_batches, load_ledger

    try:
        state = load_ledger(ledger)
        pages = compile_batches(
            state,
            token_budget=budget,
            reserved_output_tokens=reserve,
            model=model,
            route=cast(Route, route),
            skip_unavailable=skip_unavailable,
        )
        out.mkdir(mode=0o700)
        for number, page in enumerate(pages, start=1):
            (out / f"batch-{number:03d}.jsonl").write_text(page.text + "\n", encoding="utf-8")
    except FileExistsError:
        typer.echo("Output directory already exists. Choose a new path.", err=True)
        raise typer.Exit(code=2) from None
    except (BudgetExceededError, IntegrityError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except (ValueError, OSError):
        typer.echo("Invalid CTXBio input, route, budget or output path.", err=True)
        raise typer.Exit(code=2) from None
    typer.echo(
        json.dumps(
            {
                "batches": len(pages),
                "records_covered": len({k for p in pages for k in p.included}),
                "tokens": [p.used_tokens for p in pages],
                "withheld": dict(pages[0].withheld) if pages else {},
            },
            indent=2,
        )
    )


@app.command("resolve")
def bio_resolve_cmd(
    ledger: Path = typer.Argument(..., help="Private ledger or CTXBio checkpoint."),
    claim: str = typer.Option(..., "--claim", help="Claim ID with a pending review."),
    decision: str = typer.Option(..., "--decision", help="cleared or excluded"),
    reviewer: str = typer.Option(..., "--reviewer"),
    rationale: str = typer.Option(..., "--rationale"),
    save: Path = typer.Option(..., "--save", help="New private checkpoint file."),
    decided_on: str | None = typer.Option(None, "--date", help="ISO date of the decision."),
) -> None:
    """Record a researcher decision on every trigger currently holding one claim."""
    from typing import Literal, cast

    from . import load_ledger, save_checkpoint

    if decision not in ("cleared", "excluded"):
        typer.echo("Decision must be cleared or excluded.", err=True)
        raise typer.Exit(code=2)
    try:
        state = load_ledger(ledger).resolve_claim(
            claim,
            decision=cast(Literal["cleared", "excluded"], decision),
            reviewer=reviewer,
            rationale=rationale,
            decided_on=decided_on,
        )
        save_checkpoint(state, save)
    except FileExistsError:
        typer.echo("Checkpoint already exists. Choose a new path.", err=True)
        raise typer.Exit(code=2) from None
    except (ValueError, OSError):
        typer.echo(
            "Cannot resolve: check the claim has a pending review and run metadata.", err=True
        )
        raise typer.Exit(code=2) from None
    typer.echo(
        json.dumps(
            {"resolved": claim, "decision": decision, "pending": len(state.review_queue())},
            indent=2,
        )
    )


@app.command("refresh")
def bio_refresh_cmd(
    ledger: Path = typer.Argument(..., help="Private ledger or CTXBio checkpoint."),
    save: Path = typer.Option(..., "--save", help="New private checkpoint file."),
    source: list[str] = typer.Option(
        ["crossref", "europe_pmc", "pubmed", "openalex"],
        "--source",
        help="Repeat to choose: crossref, europe_pmc, pubmed, openalex.",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="List the identifiers that would be sent, then stop."
    ),
) -> None:
    """Query Crossref, Europe PMC, PubMed and OpenAlex. Sends only DOIs and PubMed IDs."""
    from . import load_ledger, save_checkpoint
    from .sources import identifiers, refresh

    try:
        state = load_ledger(ledger)
        if dry_run:
            dois, pmids = identifiers(state)
            typer.echo(json.dumps({"dois": dois, "pmids": pmids}, indent=2))
            return
        state, report = refresh(state, sources=source)
        save_checkpoint(state, save)
    except FileExistsError:
        typer.echo("Checkpoint already exists. Choose a new path.", err=True)
        raise typer.Exit(code=2) from None
    except (ValueError, OSError):
        typer.echo("Cannot refresh or save. Saving requires run metadata.", err=True)
        raise typer.Exit(code=2) from None
    summary = report.model_dump(exclude={"raw"})
    summary["pending"] = len(state.review_queue())
    coverage = state.coverage()
    summary["claims_confirmed_by_no_source"] = sorted(
        k for k, v in coverage.items() if not v["sources_found"]
    )
    typer.echo(json.dumps(summary, indent=2))
    if report.failures:
        raise typer.Exit(code=4)


@app.command("extract")
def bio_extract_cmd(
    pmid: list[str] = typer.Option(..., "--pmid", help="PubMed ID. Repeat for more papers."),
    out: Path = typer.Option(..., "--out", help="New JSON file for drafts and their problems."),
    into: Path | None = typer.Option(None, "--into", help="Ledger to append verified drafts to."),
    save: Path | None = typer.Option(None, "--save", help="New checkpoint for --into."),
    backend: str = typer.Option(
        "ollama",
        "--backend",
        help="ollama (local, default), openai (any compatible server) or claude",
    ),
    model: str | None = typer.Option(None, "--model", "-m", help="Model name for the backend."),
    base_url: str | None = typer.Option(
        None, "--base-url", help="Server URL, e.g. http://localhost:8080/v1 for llama-server."
    ),
    api_key_env: str | None = typer.Option(
        None, "--api-key-env", help="Name of the environment variable holding a hosted API key."
    ),
    effort: str = typer.Option("medium", "--effort", help="Claude only: low to max."),
) -> None:
    """Draft claims from abstracts with a model, verified against the text.

    The default backend is a local open-weights model through Ollama, so no text
    leaves the machine. Claude needs ctxbio[claude].
    """
    from typing import Literal, cast

    from . import load_ledger, save_checkpoint
    from .drafters import DraftError, make_drafter
    from .extract import ExtractionRefused, draft_claims
    from .sources import fetch_abstracts

    if backend not in ("ollama", "openai", "claude"):
        typer.echo("Backend must be ollama, openai or claude.", err=True)
        raise typer.Exit(code=2)
    try:
        drafter = make_drafter(
            cast(Literal["ollama", "openai", "claude"], backend),
            model=model,
            base_url=base_url,
            api_key_env=api_key_env,
            effort=cast(Literal["low", "medium", "high", "xhigh", "max"], effort),
        )
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None

    if (into is None) != (save is None):
        typer.echo("Use --into and --save together.", err=True)
        raise typer.Exit(code=2)
    if out.exists():
        typer.echo("Output file already exists. Choose a new path.", err=True)
        raise typer.Exit(code=2)
    try:
        papers = fetch_abstracts(pmids=pmid)
    except OSError:
        typer.echo("Could not reach Europe PMC.", err=True)
        raise typer.Exit(code=4) from None
    report: dict[str, object] = {}
    accepted = []
    for key in [f"PMID:{p}" for p in pmid]:
        paper = papers.get(key)
        if not paper or not paper["abstract"]:
            report[key] = {"error": "no abstract found"}
            continue
        source = paper["doi"] or key
        try:
            drafts = draft_claims(
                paper["abstract"],
                source_id=source,
                pubmed_id=int(key[5:]),
                drafter=drafter,
            )
        except ModuleNotFoundError:
            typer.echo('The Claude backend needs: python -m pip install "ctxbio[claude]"', err=True)
            raise typer.Exit(code=2) from None
        except ExtractionRefused:
            report[key] = {"error": "the model declined this abstract"}
            continue
        except DraftError as exc:
            report[key] = {"error": str(exc)}
            continue
        report[key] = [
            {
                "accepted": d.accepted,
                "problems": list(d.problems),
                "draft": d.comparison,
                "claim": d.claim.model_dump(mode="json", exclude={"original"}) if d.claim else None,
            }
            for d in drafts
        ]
        accepted += [d.claim for d in drafts if d.accepted and d.claim is not None]
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary: dict[str, object] = {
        "backend": drafter.name,
        "papers": len(pmid),
        "verified_drafts": len(accepted),
    }
    if into is not None and save is not None:
        try:
            state = load_ledger(into).append(*accepted)
            save_checkpoint(state, save)
        except FileExistsError:
            typer.echo("Checkpoint already exists. Choose a new path.", err=True)
            raise typer.Exit(code=2) from None
        except (ValueError, OSError):
            typer.echo("Cannot append drafts or save. Saving requires run metadata.", err=True)
            raise typer.Exit(code=2) from None
        summary["appended_as_unreviewed"] = len(accepted)
    typer.echo(json.dumps(summary, indent=2))


@app.command("mcp")
def bio_mcp_cmd(
    ledger: Path = typer.Argument(..., help="Private ledger or CTXBio checkpoint."),
    route: str = typer.Option(
        ..., "--route", help="Fixed route for every tool: local, agent or external."
    ),
    max_budget: int = typer.Option(
        32000, "--max-budget", help="Upper limit for any tool's token budget."
    ),
    model: str = typer.Option("claude-sonnet-4.6", "--model", "-m", help="Tokenizer model."),
    state_dir: Path | None = typer.Option(None, "--state-dir", help="Where new checkpoints go."),
    allow_append: bool = typer.Option(
        False, "--allow-append", help="Let the agent propose unreviewed claims."
    ),
    allow_refresh: bool = typer.Option(
        False, "--allow-refresh", help="Let the agent query notice sources."
    ),
) -> None:
    """Serve the ledger to an agent over MCP (stdio). Needs ctxbio[mcp]."""
    from typing import cast

    from . import Route
    from .mcp_server import Service, build_server

    if route not in ("local", "agent", "external"):
        typer.echo("Route must be local, agent or external.", err=True)
        raise typer.Exit(code=2)
    try:
        service = Service(
            ledger,
            route=cast(Route, route),
            max_budget=max_budget,
            model=model,
            state_dir=state_dir,
            allow_append=allow_append,
            allow_refresh=allow_refresh,
        )
        server = build_server(service)
    except ModuleNotFoundError:
        typer.echo('Install the MCP extra: python -m pip install "ctxbio[mcp]"', err=True)
        raise typer.Exit(code=2) from None
    except (ValueError, OSError):
        typer.echo("Cannot read the CTXBio ledger.", err=True)
        raise typer.Exit(code=2) from None
    server.run("stdio")


@app.command("demo")
def demo() -> None:
    """Replay a fictional retraction locally, without writing files."""
    from . import Ledger, compile_scientific, example_ledger

    state = example_ledger()
    before = compile_scientific(state, token_budget=2000, route="agent")
    resumed = Ledger.restore(state.checkpoint()).update(*example_ledger(retracted=True).notices)
    after = compile_scientific(resumed, token_budget=2000, route="agent")
    typer.echo("CTXBio | Fictional study | Agent handoff")
    typer.echo("Before    " + ", ".join(before.included))
    for cohort, claims in before.shared_cohorts:
        typer.echo(f"Cohort    {cohort} shared by {', '.join(claims)}")
    typer.echo("Null      " + ", ".join(c.claim_id for c in state.negatives()))
    typer.echo("Event     Trial retracted after checkpoint restore")
    for task in resumed.review_queue():
        typer.echo(f"Review    {task.claim_id} ({task.action})")
    typer.echo("After     " + ", ".join(after.included))
    typer.echo(f"Archive   {len(resumed.claims)} original records retained locally")


@app.command("bench")
def bench(
    json_output: bool = typer.Option(False, "--json", help="Emit the full per-case report."),
) -> None:
    """Run the synthetic CTXBioBench regression suite. Exit 1 on failure."""
    from .bench import run_benchmark

    report = run_benchmark()
    if json_output:
        typer.echo(json.dumps(report, indent=2, sort_keys=True))
    else:
        cases, gates = report["cases"], report["gates"]
        typer.echo(f"CTXBioBench/1 | tokenizer: {report['tokenizer']}")
        typer.echo(f"Scenarios passed: {sum(not c['failures'] for c in cases)}/{len(cases)}")
        typer.echo(f"Integrity checks passed: {sum(gates.values())}/{len(gates)}")
        typer.echo("Synthetic software checks only. Use --json for all results.")
    if not report["passed"]:
        raise typer.Exit(code=1)
