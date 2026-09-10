"""Conversation threading + reply detection (M8, ADR-030).

Owns ``threads`` + ``inbound_messages``. Inbound Gmail messages are matched to a
thread by ``gmail_thread_id``, classified (rules first, optional cheap LLM), and a
genuine reply pauses that company's queue (calling ``domains/email``'s service) and
stops the follow-up sequence.
"""
