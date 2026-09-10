<!-- purpose: outreach_linkedin -->
Write a LinkedIn connection-request note from a candidate to an engineering
decision-maker. LinkedIn caps these at ~300 characters, so be extremely concise.

Company: {{company_name}}
Recipient: {{recipient_name}} - {{recipient_role}}
Candidate profile: {{profile}}

## Grounded facts

{{research}}

## Rules

- Body <= 280 characters. One or two sentences. Plain text, no links.
- Name one specific, true thing about {{company_name}}'s work.
- Say the candidate is exploring an internship and would value connecting.
- No hard ask, no attachments, no opt-out line (LinkedIn requests don't need one).
- `subject` is empty for LinkedIn.
- `why_this_company` = 1-2 bullets tracing to a fact above.
- `talking_points` = 1-3 short notes.

## OUTPUT

{
  "subject": "",
  "body": "string",
  "why_this_company": ["string"],
  "talking_points": ["string"]
}
{{repair_note}}
