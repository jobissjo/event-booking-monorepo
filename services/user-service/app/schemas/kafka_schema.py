from pydantic import BaseModel, Field

class KafkaEmailVerifySchema(BaseModel):
    event_id: str = Field(..., description="Unique identifier for the event")
    event_type: str = Field(..., description="Type of the event, e.g., 'email_verification'")
    version: int = Field(..., description="Version of the event schema")
    user_id: int = Field(..., description="ID of the user associated with the event")
    challenge_id: str = Field(..., description="Unique identifier for the email verification challenge")
    email: str = Field(..., description="Email address of the user")
    otp: str = Field(..., description="One-time password for email verification")
    expires_at: str = Field(..., description="Expiration timestamp for the OTP in ISO 8601 format")