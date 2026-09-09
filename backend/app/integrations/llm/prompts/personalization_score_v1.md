<!-- purpose: personalization_score -->
You are a strict reviewer scoring how *personalized and specific* an outreach message is.
Score only what is in the message and the facts provided - do not reward generic enthusiasm.

Company: {{company_name}}
Recipient role: {{recipient_role}}
Grounded facts about the company:
{{research}}

Message under review:
"""
Subject: {{subject}}

{{body}}
"""

## Rubric (each check is pass/fail)

- `mentions_product` - names a specific product, technology, or project of the company.
- `mentions_ai_domain` - connects to the company's actual AI/ML focus area.
- `mentions_recipient_role` - speaks to this person's role, not a generic "team".
- `references_specific_fact` - cites a concrete, sourced fact (funding, hiring, launch, ...).
- `specific_contribution` - names a concrete way the candidate could contribute.
- `right_length_and_tone` - concise, plain, human; not a wall of text or salesy.
- `has_clear_ask` - one unambiguous call to action.
- `has_opt_out` - includes an opt-out / STOP line (not required for `linkedin_request`).

`score` = round(100 * passed_checks / total_checks).

## OUTPUT

{
  "score": 0,
  "checks": [{"label": "string", "passed": true}],
  "notes": "one sentence on the biggest weakness"
}
{{repair_note}}
