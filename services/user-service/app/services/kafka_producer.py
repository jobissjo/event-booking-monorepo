from app.core.config import settings
from app.schemas.kafka_schema import KafkaEmailVerifySchema
class KafkaProducerService:

    @staticmethod
    async def publish_verification_request(producer, event: KafkaEmailVerifySchema):
        await producer.send_and_wait(
            settings.KAFKA_EMAIL_TOPIC,
            value=event.model_dump(),
            key=str(event.user_id).encode("utf-8"),
        )