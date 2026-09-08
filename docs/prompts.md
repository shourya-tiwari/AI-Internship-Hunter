# Prompt versioning & the LLM response cache

How prompts are managed in this codebase (M3+, `[ADR-010]` / `[ADR-025]`).

## Where prompts live

`backend/app/integrations/llm/prompts/<purpose>_v<N>.md` — one file per version.

- `{{placeholder}}` markers are filled by `PromptTemplate.render(**vars)`.
- Each file starts with an HTML comment `<!-- purpose: <name> -->`. The offline
  `EchoLLMProvider` keys off this to return a schema-valid stub.
- The expected JSON output shape is written into the template itself (`## OUTPUT`) and
  validated against a Pydantic model in `domains/research/schemas.py`.

Current purposes: `research`, `why_company`.

## Active version resolution

`integrations/llm/prompts/__init__.py`:

```python
ACTIVE_PROMPTS = {"research": "research_v1", "why_company": "why_company_v1"}
```

An operator override wins, per purpose, without a deploy:

```
PATCH /api/v1/settings  { "updates": { "ai.prompt_versions": { "research": "research_v2" } } }
```

`resolve_version(purpose, settings["ai.prompt_versions"])` returns the effective string.

## How to bump a prompt

1. Copy `research_v1.md` → `research_v2.md`, edit it. **Never edit a shipped version in place** —
   old `company_research` / `llm_calls` rows reference it and the cache is keyed on it.
2. If the output shape changed, update the Pydantic model (`ResearchOutput`) and its tests.
3. Flip the default: `ACTIVE_PROMPTS["research"] = "research_v2"` (or set `ai.prompt_versions`
   for a staged rollout).
4. Add a CHANGELOG line. Review checklist: a prompt change **must** bump the version string.

## The response cache

- `cache_key = sha256(prompt_version + "\n" + canonical_json(context_payload))`, stored on
  `llm_calls.cache_key` (`UNIQUE`). `context_payload` is timestamp-free (sorted keys, lowercased
  URLs) so identical grounding for a company never re-bills.
- The research pipeline checks the cache **before** every model call; a hit reuses the stored
  `response`, costs `$0`, and writes no new `llm_calls` row.
- Bumping the prompt version changes every key → the whole purpose's cache is naturally bypassed.
  There is no manual cache-clear step.

## Cost & budget

- `integrations/llm/pricing.py` holds `$/1M` token prices; override/extend per model via
  `settings["ai.model_prices"]` (`{"<model>": [in, out]}`).
- `AiLedgerService.month_to_date_spend()` sums non-`failed` `llm_calls.cost_usd` for the current
  UTC month; `check_budget()` raises `AiBudgetExceeded` at `settings["ai.monthly_budget_usd"]`.
- When exceeded, the research stage stops before the next company, finalises `partial` with
  `stats.halted = "budget_exceeded"`, and logs a `sending_auto_paused`-style event
  (Telegram/Discord delivery arrives in M9).

## Offline / CI

No API key (or `AI_OFFLINE=true`) → `EchoLLMProvider` returns deterministic schema-valid JSON, so
the whole pipeline — and every test — runs with no network and no spend.
