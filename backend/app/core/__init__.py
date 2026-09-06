"""Cross-cutting infrastructure: config, database, logging, errors, security.

Nothing in ``app.core`` may import from ``app.domains``, ``app.api``,
``app.pipelines``, ``app.workers`` or ``app.integrations`` (enforced by import-linter).
"""
