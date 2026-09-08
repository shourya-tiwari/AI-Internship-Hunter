"""Company research domain (M3).

Owns ``company_research`` (one current row per company) and the append-only
``company_research_versions`` history. The research *pipeline*
(``app.pipelines.research``) does the LLM orchestration and grounding; this domain
validates, persists, versions, and promotes hot fields onto ``companies``.
"""
