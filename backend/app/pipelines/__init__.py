"""Pipeline stages (ARCHITECTURE.md section 4).

Each stage is an idempotent, resumable unit that composes domain services and
integrations. Stages hold *sequencing*, not business rules. Registered with the CLI
and the ``/pipeline`` API from M2 onward.
"""
