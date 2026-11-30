from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.outbox_event import OutboxEvent


class OutboxRepository:
    """Persistence for a single publisher worker; methods never commit."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def add(
        self, *, event_id: str, topic: str,
        message_key: str, payload: dict[str, Any],
    ) -> OutboxEvent:
        event = OutboxEvent(
            event_id=event_id, topic=topic,
            message_key=message_key, payload=payload,
        )
        self.db.add(event)
        await self.db.flush()
        return event

    async def list_unpublished(self, limit: int = 100) -> list[OutboxEvent]:
        result = await self.db.execute(
            select(OutboxEvent)
            .where(
                OutboxEvent.published_at.is_(None),
                OutboxEvent.next_attempt_at <= datetime.now(timezone.utc),
            )
            .order_by(OutboxEvent.created_at, OutboxEvent.event_id)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def mark_published(self, event_id: str) -> None:
        await self.db.execute(
            update(OutboxEvent)
            .where(
                OutboxEvent.event_id == event_id,
                OutboxEvent.published_at.is_(None),
            )
            .values(
                published_at=datetime.now(timezone.utc),
                publish_attempts=OutboxEvent.publish_attempts + 1,
            )
        )

    async def schedule_retry(self, event_id: str, delay_seconds: int = 30) -> None:
        await self.db.execute(
            update(OutboxEvent)
            .where(
                OutboxEvent.event_id == event_id,
                OutboxEvent.published_at.is_(None),
            )
            .values(
                publish_attempts=OutboxEvent.publish_attempts + 1,
                next_attempt_at=(
                    datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
                ),
            )
        )
