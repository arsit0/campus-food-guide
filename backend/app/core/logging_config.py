import logging
import re


_SECRET_ASSIGNMENT = re.compile(
    r"(?i)((?:app_secret|appsecret|openid|password|passwd|access_token|"
    r"refresh_token|authorization|token_hash|jwt_secret|user_jwt_secret|wechat_code|wx_code|"
    r"session_key|js_code|code|secret|wechat_app_secret|password_hash)"
    r"[\x22\x27]?\s*[:=]\s*[\x22\x27]?)([^\x22\x27\s,;&}]+)"
)
_BEARER_TOKEN = re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/-]+=*")
_WECHAT_URL = re.compile(r'https://api\.weixin\.qq\.com/sns/jscode2session[^\s\x22\x27]*', re.I)
_ADMIN_TOKEN = re.compile(r'\badm_[A-Za-z0-9_-]+')
_ARGON_HASH = re.compile(r'\$argon2(?:id|i|d)\$[^\s\x22\x27]+')


def redact_sensitive_text(value: str) -> str:
    value = _ADMIN_TOKEN.sub('[ADMIN_TOKEN_REDACTED]', value)
    value = _ARGON_HASH.sub('[PASSWORD_HASH_REDACTED]', value)
    value = _WECHAT_URL.sub('[WECHAT_REQUEST_REDACTED]', value)
    redacted = _BEARER_TOKEN.sub(r"\1[REDACTED]", value)
    return _SECRET_ASSIGNMENT.sub(r"\1[REDACTED]", redacted)


class SensitiveDataFilter(logging.Filter):
    """Redact common credential fields before a log record is emitted."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = "<unrenderable log message>"
        record.msg = redact_sensitive_text(rendered)
        record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if not any(isinstance(item, SensitiveDataFilter) for item in handler.filters):
            handler.addFilter(SensitiveDataFilter())
