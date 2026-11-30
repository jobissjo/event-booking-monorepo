from sqlalchemy.ext.asyncio import AsyncSession
from app.schemas.user import UserCreate, ProfileBase, Token
from app.repository.user import UserRepository
from app.core.security import verify_password, create_access_token, create_refresh_token
from app.core.exceptions import AppException
from datetime import timedelta, datetime, timezone
from app.core.config import settings
from app.repository.challenge import ChallengeRepository
from app.repository.outbox import OutboxRepository
from sqlalchemy.exc import IntegrityError
import hashlib
import hmac
from app.schemas.kafka_schema import KafkaEmailVerifySchema
import uuid
import secrets


class UserService:
    def __init__(self, user_repo: UserRepository):
        self.user_repo = user_repo

    async def register_user(self, user_create: UserCreate):
        db = self.user_repo.db
        try:
            existing_user = await self.user_repo.get_user_by_email(user_create.email)
            if existing_user:
                raise AppException(status_code=400, detail="Email already registered")

            user = await self.user_repo.create_user(user_create, is_active=False)
            challenge_id = str(uuid.uuid4())
            otp = f"{secrets.randbelow(1_000_000):06d}"
            expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
            # Bind the verifier to this challenge; never store a plain OTP hash.
            verifier = hmac.new(
                settings.SECRET_KEY.encode(),
                f"email-verification:{challenge_id}:{otp}".encode(),
                hashlib.sha256,
            ).hexdigest()
            await ChallengeRepository(db).create(
                challenge_id=challenge_id, user_id=user.id,
                otp_verifier=verifier, expires_at=expires_at,
            )
            event = KafkaEmailVerifySchema(
                event_id=str(uuid.uuid4()),
                event_type="email_verification_request", version=1,
                user_id=user.id, challenge_id=challenge_id, email=user.email,
                otp=otp, expires_at=expires_at.isoformat(),
            )
            await OutboxRepository(db).add(
                event_id=event.event_id, topic=settings.KAFKA_EMAIL_TOPIC,
                message_key=str(user.id), payload=event.model_dump(mode="json"),
            )
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise AppException(status_code=400, detail="Registration conflicts with existing data") from exc
        except Exception:
            await db.rollback()
            raise
        return user

    async def authenticate_user(self, email: str, password: str) -> Token:
        user = await self.user_repo.get_user_by_email(email)
        if not user or not verify_password(password, user.hashed_password):
            raise AppException(status_code=401, detail="Incorrect email or password")

        if not user.is_active:
            raise AppException(status_code=403, detail="User account is not active")

        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        refresh_token_expires = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

        access_token = create_access_token(
            data={"email": user.email, "role": user.role, "user_id": user.id},
            expires_delta=access_token_expires,
        )
        refresh_token = create_refresh_token(
            data={"email": user.email, "role": user.role, "user_id": user.id},
            expires_delta=refresh_token_expires,
        )

        return Token(access_token=access_token, refresh_token=refresh_token)

    async def get_user_profile(self, user_id: int):
        user = await self.user_repo.get_user_by_id(user_id)
        if not user:
            raise AppException(status_code=404, detail="User not found")
        return user

    async def update_user_profile(self, user_id: int, profile_data: ProfileBase):
        updated_profile = await self.user_repo.update_profile(user_id, profile_data)
        if not updated_profile:
            raise AppException(status_code=404, detail="Profile not found")
        user = await self.user_repo.get_user_by_id(user_id)
        return user

    async def delete_user(self, user_id: int):
        success = await self.user_repo.delete_user(user_id)
        if not success:
            raise AppException(status_code=404, detail="User not found")
        return {"detail": "User deleted successfully"}
