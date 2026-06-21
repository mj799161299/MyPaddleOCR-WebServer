from datetime import datetime, timedelta
from typing import Optional

from jose import JWTError, jwt
import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models.user import User

security = HTTPBearer()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证密码"""
    return bcrypt.checkpw(
        plain_password.encode('utf-8'),
        hashed_password.encode('utf-8')
    )


def get_password_hash(password: str) -> str:
    """获取密码哈希"""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')


def role_to_scopes(role: str) -> list[str]:
    """根据 user.role 派生 MCP 可用的 scope 列表。

    admin → 全部（包含 admin scope，可访问标记为 admin tag 的工具）
    user  → ocr:read + ocr:write（不能访问 admin tag 工具）

    返回 list 而非 tuple，以便直接塞进 JWT 的 `scopes` claim。
    """
    if role == "admin":
        return ["ocr:read", "ocr:write", "admin"]
    return ["ocr:read", "ocr:write"]


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """创建JWT Token

    payload 约定（遵循 OAuth 2.0 / MCP Resource Server 规范）：
      - sub   : str(user.id)
      - role  : "admin" | "user"   （向后兼容）
      - scope : str（空格分隔的 scope 列表，OAuth2 标准 claim，MCP JWTVerifier 读这个）
      - iss   : 签发方（与 settings.MCP_AUTH_ISSUER 一致）
      - aud   : 受众（与 settings.MCP_AUTH_AUDIENCE 一致）
      - exp   : 过期时间
      - iat   : 签发时间

    注意：FastMCP 3.4 的 JWTVerifier._extract_scopes 只认 `scope` 或 `scp` claim，
    不认 `scopes`（复数）。如果以后要换 MCP 版本，记得跟进。
    """
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    # 派生 scope（OAuth2 标准：空格分隔字符串）
    if "scope" not in to_encode and "scopes" not in to_encode and "role" in to_encode:
        to_encode["scope"] = " ".join(role_to_scopes(to_encode["role"]))
    elif "scopes" in to_encode and "scope" not in to_encode:
        # 兼容旧代码可能传 scopes=list
        to_encode["scope"] = " ".join(to_encode.pop("scopes"))
    # iss / aud 仅 MCP JWT 需要（已弃用 MCP JWT 链路，所以这里也变 optional）
    if "iss" not in to_encode and hasattr(settings, "MCP_AUTH_ISSUER"):
        to_encode["iss"] = settings.MCP_AUTH_ISSUER
    if "aud" not in to_encode and hasattr(settings, "MCP_AUTH_AUDIENCE"):
        to_encode["aud"] = settings.MCP_AUTH_AUDIENCE
    to_encode.update({"exp": expire, "iat": datetime.utcnow()})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> User:
    """获取当前认证用户"""
    token = credentials.credentials
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无效的认证凭据",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        # python-jose 3.x 默认会校验 token 里的 aud / iss claim。
        # FastAPI 这里只需要验签 + 解析 sub，不强制 aud/iss 与 MCP 一致；
        # aud/iss 仅给 MCP 的 JWTVerifier 校验用。显式关闭避免误判。
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"verify_aud": False, "verify_iss": False},
        )
        user_id_str = payload.get("sub")
        if user_id_str is None:
            raise credentials_exception
        user_id = int(user_id_str)
    except (JWTError, ValueError):
        raise credentials_exception

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise credentials_exception

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="账号已被禁用"
        )

    return user


async def require_admin(
    current_user: User = Depends(get_current_user)
) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限"
        )
    return current_user
