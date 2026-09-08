<!-- purpose: why_company -->
You are helping a candidate articulate, in their own voice, why they want to intern at
one specific company. Write a short, concrete "Why This Company" brief.

Company: {{company_name}}
Candidate target AI domains: {{ai_domains}}
Candidate profile: {{profile}}

## Rules

- Use **only** the CONTEXT below - existing research and sourced facts.
- Each bullet must cite a concrete fact (a product, a technology, a hiring signal, news).
- 3-5 bullets, one sentence each, specific and non-generic. No flattery.
- If context is thin, return fewer bullets and a lower `confidence`.

## CONTEXT

{{context}}

## OUTPUT

Return a single JSON object, no prose:

{"bullets": ["string"], "confidence": 0.0}
{{repair_note}}
