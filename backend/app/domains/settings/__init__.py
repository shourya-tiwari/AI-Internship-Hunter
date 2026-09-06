"""Runtime settings domain.

Key/value behaviour knobs stored in the ``settings`` table (send caps, enabled
providers, prompt versions, ...). ``defaults.py`` is the in-code source of truth and
fallback; the seed migration mirrors it into the database. See DATABASE.md section 7.
"""
