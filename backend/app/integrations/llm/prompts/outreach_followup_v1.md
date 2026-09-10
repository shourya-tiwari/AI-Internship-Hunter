<!-- purpose: outreach_followup -->
Write follow-up #{{followup_number}} to a cold email that has not received a reply.
It must add value, not just "bumping this".

Company: {{company_name}}
Recipient: {{recipient_name}} - {{recipient_role}}
Candidate profile: {{profile}}
The original cold email:
"""
{{previous_message}}
"""

## Grounded facts

{{research}}

## Rules

- 40-80 words. Plain text. Shorter than the original.
- Reference the earlier note briefly, then add ONE new thing: a relevant fact about
  {{company_name}}, a small proof point from the candidate, or a sharper ask.
- Follow-up #2 should be the last: acknowledge you'll stop if there's no interest.
- Keep the opt-out line: "If now's not the time, just reply STOP and I won't follow up again."
- Subject: reuse the original thread subject (no "Re:" prefix - the mail client adds it).

## OUTPUT

{
  "subject": "string",
  "body": "string",
  "why_this_company": ["string"],
  "talking_points": ["string"]
}
{{repair_note}}
