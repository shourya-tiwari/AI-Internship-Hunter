"""Email domain.

Owns the outbound email queue state machine (M6+) and the Gmail integration state
(OAuth tokens, history sync cursor). M0 defines only the persistence for that state;
the queue, dispatcher, and routes arrive in later milestones. See ARCHITECTURE.md
section 7 and DATABASE.md section 7.
"""
