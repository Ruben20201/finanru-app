import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    APP_NAME: str = "FinanRu"
    # IMPORTANTE: Usa una base PostgreSQL externa persistente (ej. Neon o Supabase)
    # para que los reinicios o despliegues en Render NO borren datos.
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql://postgres:postgres@localhost:5432/finanru",
    )
    SECRET_KEY: str = os.getenv("SECRET_KEY", "cambia-esta-clave-en-produccion-render")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 horas
    RESET_TOKEN_EXPIRE_MINUTES: int = 20  # 20 minutos para recuperar clave


settings = Settings()