<!-- purpose: reply_draft -->
The candidate sent a cold outreach email about an internship and received a reply.
Write a short, warm, specific response that keeps the conversation moving.

Company: {{company_name}}
Recipient: {{recipient_name}} - {{recipient_role}}
Candidate profile: {{profile}}

## The conversation so far

{{thread}}

## Grounded facts about the company (use these, do not invent)

{{research}}

## Rules

- 60-110 words. Plain text. Match the recipient's tone and energy.
- Directly answer any question they asked.
- If they showed interest: propose one concrete next step (a short call, sending materials).
- If they asked to talk to someone else / referred you: thank them and confirm you'll follow up.
- If it's a soft "not now": be gracious, ask when a better time would be, leave the door open.
- Do not re-pitch the whole thing. One relevant proof point maximum.
- End with the opt-out only if the thread hasn't already established a connection.

## OUTPUT

Return one JSON object, no prose:

{
  "subject": "string (reuse the thread subject, no Re: prefix)",
  "body": "string",
  "why_this_company": [],
  "talking_points": ["string"]
}
{{repair_note}}
