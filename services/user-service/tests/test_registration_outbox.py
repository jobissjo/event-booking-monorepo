import unittest
from unittest.mock import AsyncMock, patch

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import EmailVerificationChallenge, OutboxEvent, User
from app.repository.outbox import OutboxRepository
from app.repository.user import UserRepository
from app.schemas.user import UserCreate, UserResponse
from app.services.user import UserService
from app.workers import outbox_publisher


class RegistrationOutboxTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def register(self):
        async with self.sessions() as db:
            user = await UserService(UserRepository(db)).register_user(
                UserCreate(email="learner@example.com", password="test-password"),
            )
            response = UserResponse.model_validate(user)
            self.assertFalse(response.is_active)
            self.assertIsNotNone(response.profile)

    async def test_registration_persists_all_records_without_kafka(self):
        await self.register()
        async with self.sessions() as db:
            event = (await db.scalars(select(OutboxEvent))).one()
            challenge = await db.get(
                EmailVerificationChallenge, event.payload["challenge_id"],
            )
            self.assertEqual(event.event_id, event.payload["event_id"])
            self.assertEqual(len(event.payload["otp"]), 6)
            self.assertNotEqual(challenge.otp_verifier, event.payload["otp"])
            self.assertIsInstance(event.payload["expires_at"], str)
            self.assertIsNone(event.published_at)

    async def test_outbox_failure_rolls_back_user_and_challenge(self):
        with patch.object(OutboxRepository, "add", new=AsyncMock(side_effect=RuntimeError)):
            with self.assertRaises(RuntimeError):
                await self.register()
        async with self.sessions() as db:
            for model in (User, EmailVerificationChallenge, OutboxEvent):
                self.assertEqual(
                    await db.scalar(select(func.count()).select_from(model)), 0,
                )

    async def test_publication_failure_is_retried_and_success_is_recorded(self):
        await self.register()
        producer = AsyncMock()
        producer.send_and_wait.side_effect = RuntimeError("broker unavailable")
        with patch.object(outbox_publisher, "AsyncSessionLocal", self.sessions):
            await outbox_publisher.publish_batch(producer)
            async with self.sessions() as db:
                event = (await db.scalars(select(OutboxEvent))).one()
                event_id = event.event_id
                self.assertIsNone(event.published_at)
                self.assertEqual(event.publish_attempts, 1)
                self.assertEqual(await OutboxRepository(db).list_unpublished(), [])
                await OutboxRepository(db).schedule_retry(event_id, 0)
                await db.commit()
            producer.send_and_wait.side_effect = None
            await outbox_publisher.publish_batch(producer)
            async with self.sessions() as db:
                event = await db.get(OutboxEvent, event_id)
                self.assertIsNotNone(event.published_at)
                self.assertEqual(await OutboxRepository(db).list_unpublished(), [])
        self.assertEqual(producer.send_and_wait.await_count, 2)
        first, second = producer.send_and_wait.await_args_list
        self.assertEqual(first.kwargs["value"]["event_id"], second.kwargs["value"]["event_id"])
