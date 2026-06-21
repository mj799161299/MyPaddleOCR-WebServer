"""API Key 鉴权 + per-request user_id 上下文。

提供：
- APIKeyVerifier：FastMCP 协议层的 TokenVerifier 实现
  - 从 Authorization: Bearer mjocr-XXX 提取 token
  - SHA-256 比对 DB
  - 检查 is_active / expires_at
  - 60s 限频更新 last_used_at
  - 把 user_id 写入 ContextVar，供 mcp_tools 工具用

- get_actor_user_id()：工具获取当前 actor 的 user_id
  - HTTP 模式：返回 API key 拥有者的 user_id
  - stdio 模式：fallback 到 mcp_service 共享身份
"""
import contextvars
import hashlib
import time
from datetime import datetime

from fastmcp.server.auth.auth import TokenVerifier, AccessToken

from config import settings
from database import SessionLocal
from models.api_key import APIKey
from models.user import User


# ---- Per-request 上下文 ----
# 在 HTTP 模式每个请求的 verify_token 阶段写入；工具运行时读出。
# stdio 模式不写入，工具读出 None → fallback 到 mcp_service 共享身份。
_mcp_actor_user_id: contextvars.ContextVar[int | None] = contextvars.ContextVar(
    "mcp_actor_user_id", default=None
)


def get_actor_user_id() -> int:
    """返回当前 MCP 请求的 actor user_id。

    - HTTP 模式：API key 拥有者的 user_id（per-user 数据隔离）
    - stdio 模式：fallback 到 mcp_service 共享身份
    """
    uid = _mcp_actor_user_id.get()
    if uid is not None:
        return uid
    # stdio 模式 fallback：从 _helpers 取 mcp_service 的 user_id
    from mcp_tools._helpers import get_mcp_user_id
    return get_mcp_user_id()


def _set_actor_user_id(uid: int) -> None:
    """由 APIKeyVerifier.verify_token 调用，注入 per-request user_id。"""
    _mcp_actor_user_id.set(uid)


# ---- TokenVerifier ----

class APIKeyVerifier(TokenVerifier):
    """FastMCP 协议层 TokenVerifier：验 mjocr-XXX 格式 API key。

    替代原来的 JWTVerifier（JWT 链路在 MCP 端已弃用）。
    """

    # 进程内 throttle：key_id -> 上次 update last_used_at 的 epoch
    # 进程重启自动清空（不影响正确性）
    _last_used_throttle: dict[int, float] = {}

    def __init__(self, **kwargs):
        # base_url 必传（TokenVerifier 父类要求，用于资源元数据）
        # 这里不需要 public_key/jwks_uri（JWT 概念），传 base_url 即可
        super().__init__(**kwargs)

    async def verify_token(self, token: str) -> AccessToken | None:
        prefix = settings.MCP_API_KEY_PREFIX
        if not token.startswith(prefix):
            return None
        # 长度下限校验（防止暴力枚举；正常 key 总长 49）
        if len(token) < len(prefix) + 20:
            return None

        key_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with SessionLocal() as db:
            api_key = (
                db.query(APIKey)
                .filter(APIKey.key_hash == key_hash, APIKey.is_active == True)  # noqa: E712
                .first()
            )
            if not api_key:
                return None

            # 过期检查（与 is_active 独立：已过期的 key 即使 is_active=true 也拒绝）
            if api_key.is_expired():
                return None

            user = db.query(User).filter(User.id == api_key.user_id).first()
            if not user or not user.is_active:
                return None

            # 注入 per-request user_id（供工具用）
            _set_actor_user_id(user.id)

            # 60s 限频更新 last_used_at
            self._maybe_update_last_used(api_key.id)

            return AccessToken(
                token=token,
                client_id=str(user.id),
                scopes=api_key.scopes.split(),
                subject=user.username,
                claims={
                    "role": user.role,
                    "key_id": api_key.id,
                    "key_name": api_key.name,
                },
            )

    def _maybe_update_last_used(self, key_id: int) -> None:
        """60s 内同 key 只更新一次 last_used_at。"""
        now = time.time()
        last = self._last_used_throttle.get(key_id, 0.0)
        if now - last < 60.0:
            return
        self._last_used_throttle[key_id] = now

        with SessionLocal() as db:
            k = db.query(APIKey).filter(APIKey.id == key_id).first()
            if k:
                k.last_used_at = datetime.utcnow()
                db.commit()
