from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    serial_port: str = "COM3"
    serial_baudrate: int = 115200
    model_path: str = "models/modelo.onnx"
    cors_origins: list[str] = ["http://localhost:4200"]

    # Bases de datos (credenciales solo desde variables de entorno / .env, nunca en el repo)
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str
    postgres_password: str
    postgres_db: str

    mongo_host: str = "localhost"
    mongo_port: int = 27017
    mongo_user: str
    mongo_password: str
    mongo_db: str


settings = Settings()
