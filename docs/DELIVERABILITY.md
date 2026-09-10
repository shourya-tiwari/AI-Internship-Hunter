# Email deliverability

Outreach is sent through the Gmail API from a **dedicated Google Workspace account**
on `GMAIL_SENDING_DOMAIN` (ADR-028, Q2) — never a personal inbox, never the domain
you receive on. This doc is the setup + operating guide for staying out of spam.

## DNS: SPF, DKIM, DMARC

Set these on `GMAIL_SENDING_DOMAIN` before sending anything.

### SPF
One TXT record at the domain root authorising Google:

```
v=spf1 include:_spf.google.com ~all
```

(`~all` softfail while warming; tighten to `-all` once stable. Never exceed 10 DNS lookups.)

### DKIM
In Google Admin → Apps → Google Workspace → Gmail → **Authenticate email**: generate a
**2048-bit** key, publish the TXT record it gives you at `google._domainkey.<domain>`, then click
**Start authentication**. Verify:

```bash
dig +short TXT google._domainkey.<domain>
```

### DMARC
Start in monitor mode, then enforce:

```
# week 1-2: observe
v=DMARC1; p=none; rua=mailto:dmarc@<domain>; fo=1
# week 3+: quarantine, then reject
v=DMARC1; p=quarantine; pct=100; rua=mailto:dmarc@<domain>
v=DMARC1; p=reject; rua=mailto:dmarc@<domain>
```

Confirm with a checker (e.g. `dig +short TXT _dmarc.<domain>`) and read the weekly `rua` reports —
they tell you if SPF/DKIM alignment is actually passing.

### Optional but recommended
- **MTA-STS** + **TLS-RPT** — enforce TLS on inbound (matters if replies route back through you).
- **BIMI** — only after `p=reject` is stable; needs a VMC. Cosmetic.

## Warmup schedule

A brand-new sending domain has no reputation. Ramp slowly — this is enforced in code by
`settings.sending.warmup` (`{enabled, start_cap, step, every_days}`), which caps the **effective
daily limit** below `sending.daily_cap` until the ramp completes.

| Phase | Days | Effective daily cap | Notes |
|---|---|---|---|
| Seed | 1–3 | 5 | reply to a couple by hand; get a human reply |
| Ramp | 4–14 | +5 every 2 days (→ ~25) | keep bounce rate < 3%, spam complaints ~0 |
| Steady | 15+ | `sending.daily_cap` (default 20) | one operator's realistic volume |

Rules while warming:
- Send only to **verified** addresses (`contacts.email_status = verified`). The pipeline already
  refuses to promote guessed emails.
- Keep `sending.min_gap_seconds` / `max_gap_seconds` randomised (default 15–120 min) so traffic
  looks human — the bulk scheduler (`domains/email/policy.plan_slots`) does this.
- If `sending.global_paused` trips (rolling bounce-rate guard, `BounceService`), **stop and fix the
  list** — do not just clear the flag. Bounces are the fastest way to a blocklist.

## Unsubscribe / opt-out enforcement

Every outreach email carries an opt-out line. Three layers:

1. **Prompt** — `outreach_cold_v1` / `outreach_followup_v1` instruct the model to end with
   *"If you'd rather I not follow up, just reply STOP."*
2. **Score gate** — the personalization judge (`personalization_score_v1`) checks `has_opt_out`;
   a draft without one scores lower and is flagged `needs_review`.
3. **Hard guarantee (M11)** — `domains/email/compliance.ensure_opt_out_footer` runs in the
   dispatcher just before the Gmail call: if the body has no recognisable opt-out phrase, a
   plain-text footer is appended. There is **no path** to send outreach without one.

When someone replies STOP / "unsubscribe" / "remove me", `domains/threads/classify` tags the intent,
the thread closes, the queue pauses, and the address should be added to `suppression_list`
(`reason=opt_out`) — after which `SuppressionService.is_suppressed` blocks it at both `enqueue` and
the dispatcher's pre-send re-check (tested in `tests/integration/test_deliverability.py`).

## Monitoring

- **`/metrics`** — `aih_email_queue_depth`, `aih_emails_sent_1h`, plus `email_events` for the
  `bounced` count that feeds the auto-pause.
- **Google Postmaster Tools** — add `GMAIL_SENDING_DOMAIN`; watch the spam rate (keep < 0.1%),
  domain reputation, and authentication pass rates.
- **DMARC `rua` reports** — weekly, alignment must stay green.
- **The dashboard** bounce-rate tile and the `sending_auto_paused` notification.
