"""Business domains.

Each domain package owns ``models``, ``schemas``, ``repository``, ``service`` and
``router``. Domains never import each other's internals - cross-domain calls go
through the target domain's ``service`` (enforced by import-linter).
"""
