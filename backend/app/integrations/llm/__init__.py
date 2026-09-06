"""LLM provider abstraction (ADR-010).

M0 defines only the interface. Concrete providers (OpenAI, OpenRouter), model
routing, prompt versioning, response caching, and the cost ledger arrive in M3.
"""
