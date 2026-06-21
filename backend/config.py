import os
import secrets
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # pydantic-settings v2 风格 model_config：明确 extra="ignore"，
    # 避免 .env 中存在未声明键时（如 FRONTEND_PORT）被 pydantic 拒绝。
    # 旧版 class Config: env_file = ".env" 在 v2 下不会正确传递 extra 设置。
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    APP_NAME: str = "OCR扫描工具 Web版"
    DEBUG: bool = False
    HOST: str = "0.0.0.0"
    # 默认 8080（8000 常被其他服务占用）；可通过 .env 中 PORT=8000 改回
    PORT: int = 8080

    # 前端端口（仅提示，后端不读取；显式声明以便 extra="ignore" 兜底生效前也能工作）
    FRONTEND_PORT: int = 5173

    # JWT配置
    SECRET_KEY: str = "your-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24小时
    AUTO_GENERATE_SECRET_KEY: bool = True

    # 数据库配置
    DATABASE_URL: str = "sqlite:///./ocr_web.db"

    # 文件存储配置
    UPLOAD_DIR: str = os.path.join(os.path.dirname(__file__), "uploads")
    EXPORT_DIR: str = os.path.join(os.path.dirname(__file__), "exports")
    MAX_FILE_SIZE: int = 10 * 1024 * 1024  # 10MB
    MAX_REQUEST_SIZE: int = 50 * 1024 * 1024  # 50MB

    # CORS配置
    CORS_ORIGINS: list = ["http://localhost:5173", "http://localhost:3000"]
    CORS_ALLOW_CREDENTIALS: bool = True

    # SSL / HTTPS 配置
    SSL_ENABLED: bool = False
    SSL_CERTFILE: str = ""
    SSL_KEYFILE: str = ""
    SSL_KEYFILE_PASSWORD: str = ""

    # 速率限制
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_DEFAULT: str = "120/minute"
    RATE_LIMIT_LOGIN: str = "10/minute"
    RATE_LIMIT_UPLOAD: str = "30/minute"
    RATE_LIMIT_REGISTER: str = "5/minute"

    # 受信主机（Host 头校验）
    TRUSTED_HOSTS: list = ["*"]

    # OCSP / Cert 自动续期（预留）
    SSL_AUTO_RENEW: bool = False

    # OCR服务配置
    OCR_SERVER_URL: str = "http://127.0.0.1:7950/v1"

    # MCP (Model Context Protocol) 服务器配置
    MCP_ENABLED: bool = True
    MCP_USERNAME: str = "mcp_service"
    MCP_PASSWORD: str = ""  # 留空时启动时自动生成（启动日志中打印一次）
    MCP_HTTP_HOST: str = "127.0.0.1"  # HTTP 模式监听地址（仅 --http 时生效）
    MCP_HTTP_PORT: int = 8001
    MCP_RECOGNIZE_TIMEOUT: int = 300  # 单个文件识别最长等待秒数

    # ---- MCP HTTP 鉴权（仅 --http 模式生效；stdio 模式不鉴权） ----
    # 启用后，调用方必须在 HTTP 头携带 `Authorization: Bearer mjocr-XXX` 格式的
    # API key（在 Web UI 的 /api-keys 页面生成）。关闭后，HTTP 模式完全开放。
    MCP_AUTH_ENABLED: bool = True
    # API key 前缀（创建时写 DB、verify 时校验前缀）
    MCP_API_KEY_PREFIX: str = "mjocr-"

    # 是否静默 uvicorn 的 "Invalid HTTP request received." 噪声 WARNING。
    # 当 HOST=0.0.0.0 时强烈建议保持 True（LAN 端口扫描/Vite HMR/Clash 健康检查等
    # 会反复发送裸 TCP 字节，触发 uvicorn 协议层打印该警告）。
    SUPPRESS_INVALID_HTTP_WARNINGS: bool = True


settings = Settings()

# 启动时自动生成 SECRET_KEY：
#   - AUTO_GENERATE_SECRET_KEY=False 时不自动生成（用户自己负责）
#   - AUTO_GENERATE_SECRET_KEY=True 且 SECRET_KEY 是占位符 / 空字符串 → 随机生成
#   - 生成的密钥会**回写到 backend/.env**（保留其他键），确保多个进程（FastAPI 后端
#     + MCP server 启动器等）共享同一密钥，否则各自生成的 token 无法跨进程验证
if settings.AUTO_GENERATE_SECRET_KEY and (
    not settings.SECRET_KEY
    or settings.SECRET_KEY == "your-secret-key-change-in-production"
):
    settings.SECRET_KEY = secrets.token_urlsafe(64)
    # 回写 .env：保持其他键不变，upsert SECRET_KEY=...
    try:
        from dotenv import set_key as _dotenv_set
        _env_path = os.path.join(os.path.dirname(__file__), ".env")
        _dotenv_set(_env_path, "SECRET_KEY", settings.SECRET_KEY, quote_mode="always")
    except Exception:
        # 回写失败也不影响本次启动（仅下次启动会再生成新 key）
        pass
