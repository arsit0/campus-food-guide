from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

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
    # Provisional development limits; deployment must set these explicitly.
    upload_root: Path = Path(__file__).resolve().parents[2] / 'uploads'
    upload_metadata_root: Path = Path(__file__).resolve().parents[2] / '.upload_metadata'
    upload_public_base_url: str = 'http://127.0.0.1:8000'
    upload_max_bytes: int = Field(default=8*1024*1024, ge=1)
    upload_max_pixels: int = Field(default=16000000, ge=1)
    upload_max_edge: int = Field(default=8192, ge=1)
    upload_compress_threshold: int = Field(default=512*1024, ge=1)
    upload_quality: int = Field(default=85, ge=1, le=95)
    upload_retention_hours: int = Field(default=24, ge=1)

    @model_validator(mode='after')
    def validate_upload_configuration(self):
        root, meta = self.upload_root.resolve(), self.upload_metadata_root.resolve()
        if root == meta or meta.is_relative_to(root) or root.is_relative_to(meta):
            raise ValueError('Image and metadata directories must be separate')
        url = urlsplit(self.upload_public_base_url)
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or not (url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('localhost','127.0.0.1','::1')))):
            raise ValueError('Invalid trusted upload public URL')
        if self.environment not in ('development','test'):
            explicit = {'upload_public_base_url','upload_max_bytes','upload_max_pixels','upload_max_edge',
                        'upload_compress_threshold','upload_quality','upload_retention_hours'}
            if url.scheme != 'https' or not explicit.issubset(self.model_fields_set):
                raise ValueError('Deployment requires explicit HTTPS URL and upload limits')
        return self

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
