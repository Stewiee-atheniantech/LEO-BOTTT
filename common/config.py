from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Discord
    DISCORD_TOKEN: str
    DISCORD_NOTIFICATION_CHANNEL_ID: int | None = None

    # Database
    DATABASE_URL: str

    # Hostinger SMTP
    SMTP_HOST: str = "smtp.hostinger.com"
    SMTP_PORT: int = 587
    SMTP_USER: str
    SMTP_PASSWORD: str
    SMTP_FROM: str

    # URLs
    TRACKING_BASE_URL: str = "https://adanigas.org/t"
    DESTINATION_URL: str = "https://adanigas.org/Report_Phishing/"

    class Config:
        env_file = ".env"


settings = Settings()
