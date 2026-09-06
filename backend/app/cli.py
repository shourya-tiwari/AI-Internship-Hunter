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


_REGISTERED_STAGES: dict[str, object] = {}  # populated from M2


@pipeline_app.command("list")
def pipeline_list() -> None:
    """List registered pipeline stages."""
    if not _REGISTERED_STAGES:
        typer.echo("No pipeline stages registered yet (added from milestone M2).")
        return
    for name in sorted(_REGISTERED_STAGES):
        typer.echo(name)


@pipeline_app.command("run")
def pipeline_run(stage: str) -> None:
    """Run a single pipeline STAGE."""
    if stage not in _REGISTERED_STAGES:
        typer.secho(f"stage '{stage}' is not available yet", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)


if __name__ == "__main__":
    cli()
