"""Run one instance: python -m app.workers.outbox_publisher."""
import asyncio
import json
import logging

from aiokafka import AIOKafkaProducer

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine
from app.repository.outbox import OutboxRepository

logger = logging.getLogger(__name__)


async def publish_batch(producer) -> int:
    async with AsyncSessionLocal() as db:
        repo = OutboxRepository(db)
        events = await repo.list_unpublished(limit=50)
        for event in events:
            try:
                await producer.send_and_wait(
                    event.topic, key=event.message_key.encode(), value=event.payload,
                )
            except Exception:
                # Never log the payload or exception text: they may contain an OTP.
                logger.warning("Publication failed for event %s", event.event_id)
                await repo.schedule_retry(event.event_id)
            else:
                await repo.mark_published(event.event_id)
            await db.commit()
        return len(events)


async def main():
    # Reconnect after broker failures without affecting the HTTP application.
    try:
        while True:
            producer = AIOKafkaProducer(
                bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
                value_serializer=lambda value: json.dumps(value).encode(),
                enable_idempotence=True,
            )
            try:
                await producer.start()
                while True:
                    await publish_batch(producer)
                    await asyncio.sleep(1)
            except Exception as exc:
                logger.warning("Publisher restarting after %s", type(exc).__name__)
            finally:
                await producer.stop()
            await asyncio.sleep(5)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
