"""Audit-event hook (placeholder for Task 23).

Auth code calls ``emit`` at every security-relevant moment. For now the event is logged
(structured, with sensitive field names redacted by ``app.core.logging``). Task 23 will
persist the same calls to the ``audit_logs`` table without touching the call sites.

Never pass passwords, tokens, or cookies as fields.
"""

import logging
from typing import Any

logger = logging.getLogger("app.audit")


def emit(event: str, **fields: Any) -> None:
    logger.info("audit event", extra={"audit_event": event, **fields})
