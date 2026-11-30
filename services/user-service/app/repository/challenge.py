from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.email_verify_challenge import EmailVerificationChallenge


class ChallengeRepository:
    """Verification persistence. The calling service owns the transaction."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self, *, challenge_id: str, user_id: int,
        otp_verifier: str, expires_at: datetime,
    ) -> EmailVerificationChallenge:
        challenge = EmailVerificationChallenge(
            id=challenge_id, user_id=user_id,
            otp_verifier=otp_verifier, expires_at=expires_at,
        )
        self.db.add(challenge)
        await self.db.flush()
        return challenge

    async def get_by_id(self, challenge_id: str) -> EmailVerificationChallenge | None:
        return await self.db.get(EmailVerificationChallenge, challenge_id)

    async def invalidate_pending(self, user_id: int) -> None:
        await self.db.execute(
            update(EmailVerificationChallenge)
            .where(
                EmailVerificationChallenge.user_id == user_id,
                EmailVerificationChallenge.consumed_at.is_(None),
                EmailVerificationChallenge.invalidated_at.is_(None),
            )
            .values(invalidated_at=datetime.now(timezone.utc))
        )

