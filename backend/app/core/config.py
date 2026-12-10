from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Zhongshen Food API"
    environment: str = "development"
    log_level: str = "INFO"
    sql_echo: bool = False
    wechat_app_id: str = ''
    wechat_app_secret: SecretStr = SecretStr('')
    user_jwt_secret: SecretStr = SecretStr('')
    wechat_mock_login_enabled: bool = False

    @model_validator(mode='after')
    def validate_mock_environment(self):
        if self.wechat_mock_login_enabled and self.environment != 'development':
            raise ValueError('Mock login is only available in development')
        return self

    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "root"
    db_password: SecretStr = SecretStr("")
    db_name: str = "zhongshen_food"

    cors_origins: list[str] = Field(default_factory=list)

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="mysql+pymysql",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"charset": "utf8mb4"},
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
