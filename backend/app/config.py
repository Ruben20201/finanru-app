import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    APP_NAME: str = "FinanRu"
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql://postgres:postgres@localhost:5432/finanru",
    )
    SECRET_KEY: str = os.getenv("SECRET_KEY", "cambia-esta-clave-en-produccion-render")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24
    RESET_TOKEN_EXPIRE_MINUTES: int = 20


settings = Settings()