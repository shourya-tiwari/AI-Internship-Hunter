"""Command-line entrypoint.

The CLI calls the same service layer as the API, so every pipeline stage can be run
(and tested) without n8n. M0 ships the skeleton; stages are registered from M2.

Usage::

    python -m app.cli --help
    python -m app.cli version
    python -m app.cli db upgrade
    python -m app.cli pipeline list
"""

from __future__ import annotations

import json

import typer

from app import __version__
from app.core.config import get_settings

cli = typer.Typer(help="AI Internship Hunter - operator CLI", no_args_is_help=True)
pipeline_app = typer.Typer(help="Run pipeline stages", no_args_is_help=True)
db_app = typer.Typer(help="Database maintenance", no_args_is_help=True)
cli.add_typer(pipeline_app, name="pipeline")
cli.add_typer(db_app, name="db")


@cli.command()
def version() -> None:
    """Print the backend version and active environment."""
    settings = get_settings()
    typer.echo(f"aih-backend {__version__} (environment={settings.environment})")


@db_app.command("upgrade")
def db_upgrade(revision: str = typer.Argument("head")) -> None:
    """Apply Alembic migrations up to REVISION (default: head)."""
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), revision)
    typer.echo(f"migrated to {revision}")


@db_app.command("current")
def db_current() -> None:
    """Show the current migration revision."""
    from alembic import command
    from alembic.config import Config

    command.current(Config("alembic.ini"))


_STAGES = (
    "discovery",
    "research",
    "contact-discovery",
    "outreach-gen",
    "reply-scan",
    "followups",
)


@pipeline_app.command("list")
def pipeline_list() -> None:
    """List runnable pipeline stages."""
    for name in _STAGES:
        typer.echo(name)


@pipeline_app.command("run")
def pipeline_run(
    stage: str,
    providers: str = typer.Option("", help="discovery: comma-separated provider keys"),
    company: str = typer.Option(
        "", help="research / contact-discovery / outreach-gen: comma-separated company ids"
    ),
    force: bool = typer.Option(
        False, help="research / contact-discovery / outreach-gen: re-run for fresh/late-stage rows"
    ),
) -> None:
    """Run a pipeline STAGE synchronously (no Celery)."""
    if stage not in _STAGES:
        typer.secho(
            f"stage '{stage}' is not available ({', '.join(_STAGES)})",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=2)

    from app.core.db import session_scope
    from app.pipelines.models import RunTrigger
    from app.pipelines.repository import PipelineRunRepository

    ids = [c.strip() for c in company.split(",") if c.strip()] or None

    if stage == "discovery":
        from app.integrations import sources  # noqa: F401  (registers providers)
        from app.pipelines.discovery import DISCOVERY_KIND, run_discovery_sync

        keys = [k.strip() for k in providers.split(",") if k.strip()] or None
        with session_scope() as session:
            run = PipelineRunRepository(session).create(
                kind=DISCOVERY_KIND, trigger=RunTrigger.CLI.value, correlation_id=None
            )
            session.commit()
            stats = run_discovery_sync(session, run, provider_keys=keys)
    elif stage == "research":
        from app.pipelines.research import RESEARCH_KIND, run_research_sync

        with session_scope() as session:
            run = PipelineRunRepository(session).create(
                kind=RESEARCH_KIND, trigger=RunTrigger.CLI.value, correlation_id=None
            )
            session.commit()
            stats = run_research_sync(session, run, company_ids=ids, force=force)
    elif stage == "contact-discovery":
        from app.pipelines.contact_discovery import (
            CONTACT_DISCOVERY_KIND,
            run_contact_discovery_sync,
        )

        with session_scope() as session:
            run = PipelineRunRepository(session).create(
                kind=CONTACT_DISCOVERY_KIND, trigger=RunTrigger.CLI.value, correlation_id=None
            )
            session.commit()
            stats = run_contact_discovery_sync(session, run, company_ids=ids, force=force)
    elif stage == "outreach-gen":
        from app.pipelines.outreach_gen import OUTREACH_GEN_KIND, run_outreach_gen_sync

        with session_scope() as session:
            run = PipelineRunRepository(session).create(
                kind=OUTREACH_GEN_KIND, trigger=RunTrigger.CLI.value, correlation_id=None
            )
            session.commit()
            stats = run_outreach_gen_sync(session, run, company_ids=ids, force=force)
    elif stage == "reply-scan":
        from app.pipelines.reply_scan import REPLY_SCAN_KIND, run_reply_scan_sync

        with session_scope() as session:
            run = PipelineRunRepository(session).create(
                kind=REPLY_SCAN_KIND, trigger=RunTrigger.CLI.value, correlation_id=None
            )
            session.commit()
            stats = run_reply_scan_sync(session, run)
    else:
        from app.pipelines.followups import FOLLOWUPS_KIND, run_followups_sync

        with session_scope() as session:
            run = PipelineRunRepository(session).create(
                kind=FOLLOWUPS_KIND, trigger=RunTrigger.CLI.value, correlation_id=None
            )
            session.commit()
            stats = run_followups_sync(session, run)

    typer.echo(json.dumps({"run_id": str(run.id), **stats}, indent=2, default=str))


if __name__ == "__main__":
    cli()
