"""Who is changing a rule, and the clock the revision records."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class Actor:
    """The signed-in user and the request clock."""

    user_id: UUID
    now: datetime
