from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    serial_port: str = "COM3"
    serial_baudrate: int = 115200
    model_path: str = "models/modelo.onnx"
    cors_origins: list[str] = ["http://localhost:4200"]


settings = Settings()
