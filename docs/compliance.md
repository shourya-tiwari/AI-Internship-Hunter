# compliance.md

Contact-data compliance policy for **AI Internship Hunter**. Resolves open question **Q1**
(see [`DECISIONS.md`](./DECISIONS.md)) and governs milestones **M4** (contact discovery + email
resolution) onward. `[ADR-012]`

This is a **single-user, personal** tool used to contact engineering decision-makers about
internship opportunities. It is not a marketing platform and never sends at marketing volume.

---

## 1. Principles (privacy-first)

1. **Public data only.** Store only professional contact information that is already publicly
   available — a person's name, public role/title, employer, a public professional profile URL
   (LinkedIn/GitHub), and a work email **only** when it is publicly listed or independently
   verified. No home addresses, personal emails, phone numbers, or any special-category data.
2. **No fabricated or guessed emails are ever used.** Pattern inference may *propose* an address,
   but a proposed address is only promoted to a usable `contacts.email` after it is
   **independently verified** (MX + SMTP deliverability) or corroborated by a public listing.
   Unverified guesses are retained **only** as provenance candidates and are never send-eligible.
   `[ADR-012]`
3. **Provenance on everything.** Every contact records where the person was found (source URL /
   provider, timestamp). Every email candidate records `{provider, confidence, verification_method,
   verification_status, verified_at, provenance}`.
4. **Verify before send.** An email is eligible for outreach only when `email_status = verified`
   (independently confirmed) or it was taken verbatim from a public listing on the company's own
   property. `guessed` / `risky` / `bounced` / `unknown` are never sent.
5. **Suppression is enforced twice** — at write time (a suppressed address/domain is never stored
   as a contact email) and again at send time (M6), because a bounce or opt-out can land in the
   gap.
6. **Opt-out in every message.** Every generated outreach email template includes a plain-text
   unsubscribe / "reply STOP and I won't contact you again" line. An opt-out reply adds the
   address to the suppression list (`opt_out`).
7. **Stricter handling for EU/UK contacts.** When `companies.hq_country` is in the EU/EEA or UK,
   contacts are flagged `review_required` and are **held from any automated outreach pipeline**
   until the operator explicitly reviews and clears them. Pattern-inferred emails for EU/UK
   contacts are never auto-promoted — only publicly listed or manually confirmed addresses.
8. **Auditability.** Contacts, email candidates, verification attempts, suppression entries, and
   (from M5) outreach drafts all carry timestamps and provenance. Nothing is silently mutated.

## 2. Lawful basis

**Legitimate interest** (GDPR Art. 6(1)(f)): a job-seeker contacting a company's hiring
decision-makers about a genuine, relevant opportunity, using public professional contact data,
at low volume, with an easy opt-out. A balancing test is recorded here: the processing is
limited to public professional data, is expected by people in hiring-adjacent roles, causes
minimal impact, and is immediately reversible on request.

For EU/UK contacts the balance is treated as narrower — hence the `review_required` gate and the
"public listing or manual confirmation only" rule for their emails.

## 3. Retention

| Data | Retention |
|---|---|
| Contact with no outreach and no engagement | **12 months** from creation, then automatic hard purge (M11 retention job) + a suppression tombstone so it is not re-discovered. |
| Contact that has been contacted or has replied | Kept while the application lifecycle is active; reviewed annually. |
| `raw_payload` / provenance blobs | Trimmed at ingestion; capped and aged by the M11 retention job. |
| Suppression entries | Kept indefinitely (they are the "do not contact" record). |

## 4. Data-subject requests

- **Erasure** — `DELETE /contacts/{id}` performs a **hard** delete (overrides the normal
  soft-delete) and writes a suppression entry (`gdpr`) so the address/person is never
  re-imported. `[ADR-018]`
- **Objection / opt-out** — any "stop contacting me" signal (reply, form, manual) → suppression
  (`opt_out`) + the contact's `email_status` set so it is ineligible.
- **Access** — the operator can export a contact's full record (fields + provenance +
  verification history + outreach history) on request.

## 5. What we do NOT do

- No scraping of LinkedIn / Wellfound member data (ADR-011).
- No purchase of bulk contact lists.
- No use of an address that failed verification and has no public listing.
- No contacting `role_category = other` / non-decision-makers by default.
- No sending without the operator's configured mode (manual approval is the default — ADR-013).

## 6. Where this is enforced in code

| Rule | Enforcement point |
|---|---|
| Public-only, provenance | `integrations/contacts/*` providers emit `ContactCandidate` with `provenance`; `pipelines/contact_discovery.py` persists it. |
| No guessed emails promoted | `pipelines/contact_discovery.py` email-resolution step: only `verified` / `public_listing` candidates set `contacts.email`. |
| Verify before send | `contacts.email_status`; outreach eligibility (`M5`) and the dispatcher (`M6`) filter on it. |
| Suppression at write | `ContactService.ingest` checks `SuppressionService.is_suppressed` before storing an email. |
| EU/UK gate | `contacts.review_status`; `contact_discovery` sets it from `companies.hq_country`; `outreach_gen` skips `review_required`. |
| Opt-out line | outreach prompt templates (`outreach_cold_v1.md`, follow-ups) require it; a check in the personalization rubric. |
| Retention | M11 purge job (`stale un-engaged contacts`). |
