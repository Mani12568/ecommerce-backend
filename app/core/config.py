from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    PAYMENT_SECRET: str
    TEST_DATABASE_URL: str | None = None

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()