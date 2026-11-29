from app.core.config import EnvironmentSettings


class AuthModuleConfig(EnvironmentSettings):
    """Auth module specific configuration."""

    # JWT settings
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15  # 15 minutes (short-lived access token)
    refresh_token_expire_days: int = 30    # 30 days (long-lived refresh token)
    
    # Password settings
    min_password_length: int = 8
    max_password_length: int = 72
    
    # Email settings
    max_email_length: int = 255

    # Email verification
    email_verification_required: bool = True
    verification_token_expire_hours: int = 24
