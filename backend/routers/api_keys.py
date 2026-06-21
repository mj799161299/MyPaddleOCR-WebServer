"""API Key 管理路由

提供 5 个端点（与计划书一致）：
  - POST   /api/keys         创建（仅此一次返回完整 key）
  - GET    /api/keys         列表（admin 看全部，普通用户看自己）
  - GET    /api/keys/{id}    详情（admin 看任意，普通用户看自己）
  - PATCH  /api/keys/{id}    改 name / is_active / expires_at
  - DELETE /api/keys/{id}    硬删（admin 可删任意，普通用户删自己）

权限策略统一：非 admin 用户尝试操作别人的 key 一律 403。
"""
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models.api_key import APIKey
from models.user import User
from utils.security import get_current_user, require_admin


router = APIRouter(prefix="/api/keys", tags=["API Keys"])


# ---- 工具函数 ----

def _generate_api_key() -> tuple[str, str, str]:
    """生成 (full_key, key_hash, key_prefix)。

    - full_key: 仅在创建瞬间返回给客户端
    - key_hash: SHA-256 hex，存 DB（不可逆，DB 泄露也不暴露 key）
    - key_prefix: 前 12 字符，存 DB 用于 UI 展示
    """
    raw = secrets.token_urlsafe(32)  # 43 chars base64
    full_key = f"{settings.MCP_API_KEY_PREFIX}{raw}"
    key_hash = hashlib.sha256(full_key.encode("utf-8")).hexdigest()
    # 完整 prefix = 设定前缀 + raw 前 N 字符，确保 prefix 含完整品牌前缀
    # 例：settings.MCP_API_KEY_PREFIX = "mjocr-" → prefix = "mjocr-AbCd12..."
    key_prefix = full_key[:12]
    return full_key, key_hash, key_prefix


def _serialize_key(k: APIKey, username: Optional[str] = None,
                   include_full_key: bool = False, full_key: Optional[str] = None) -> dict:
    """序列化单条 key 给前端。

    include_full_key=True 时（仅创建瞬间）才把完整 key 放进响应。
    其他情况只暴露 key_prefix（前面 12 字符）。
    """
    now = datetime.utcnow()
    expired = k.is_expired()

    out = {
        "id": k.id,
        "name": k.name,
        "key_prefix": k.key_prefix,
        "scopes": k.scopes,
        "is_active": k.is_active,
        "expires_at": k.expires_at.isoformat() if k.expires_at else None,
        "is_expired": expired,
        "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
        "created_at": k.created_at.isoformat() if k.created_at else None,
    }
    if username is not None:
        out["user_id"] = k.user_id
        out["username"] = username
    if include_full_key and full_key:
        out["key"] = full_key
    return out


def _can_access_key(current_user: User, key: APIKey) -> bool:
    """检查 current_user 是否有权访问（读/改/删）key。

    - admin: 可以访问任何 key
    - 普通用户: 只能访问自己的
    """
    return current_user.role == "admin" or key.user_id == current_user.id


# ---- Pydantic models ----

class APIKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    scopes: Optional[List[str]] = Field(
        default=None,
        description="OAuth2 scope 列表。默认 ['ocr:read', 'ocr:write']；admin 用户可加 'admin'",
    )
    # 二选一：相对过期天数（>0），或绝对过期时间（ISO 8601，未来时刻）
    expires_in_days: Optional[int] = Field(
        default=None, ge=1, le=3650,  # 1 天 ~ 10 年
        description="相对过期天数；与 expires_at 互斥",
    )
    expires_at: Optional[datetime] = Field(
        default=None,
        description="绝对过期时间（ISO 8601）；与 expires_in_days 互斥",
    )

    @field_validator("scopes")
    @classmethod
    def _validate_scopes(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        allowed = {"ocr:read", "ocr:write", "admin"}
        bad = set(v) - allowed
        if bad:
            raise ValueError(f"invalid scopes: {sorted(bad)}; allowed: {sorted(allowed)}")
        if not v:
            raise ValueError("scopes must be non-empty")
        return v

    def resolve_expires_at(self) -> Optional[datetime]:
        """根据 expires_in_days 或 expires_at 计算最终过期时间。"""
        if self.expires_in_days is not None and self.expires_at is not None:
            raise ValueError("expires_in_days and expires_at are mutually exclusive")
        if self.expires_in_days is not None:
            return datetime.utcnow() + timedelta(days=self.expires_in_days)
        if self.expires_at is not None:
            if self.expires_at <= datetime.utcnow():
                raise ValueError("expires_at must be in the future")
            return self.expires_at
        return None  # 永不过期


class APIKeyUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    is_active: Optional[bool] = None
    # 改过期时间：传 None 不动；传具体值（"永不过期"用特殊 sentinel）来覆盖
    # 这里用 expires_at: Optional[datetime]；None 表示"永不过期"
    expires_at: Optional[datetime] = Field(
        default=None,
        description="设为 None 表示永不过期（注意：这里 None 是值而非'不修改'）",
    )
    # 区分"不修改 expires_at"和"清空为永不过期"——用 expires_in_days=None + 一个标记字段
    # 简单起见：PATCH 暂不允许改 expires_at（避免歧义），需要时 DELETE + 重建
    # 真的支持：再补一个字段 `clear_expires_at: bool`

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v):
        if v is not None and not v.strip():
            raise ValueError("name must not be blank")
        return v


# ---- 端点 ----

@router.post("", status_code=status.HTTP_201_CREATED, summary="创建 API key")
async def create_api_key(
    body: APIKeyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """创建 API key。

    - 完整 key **仅此一次**返回（前端用弹窗展示 + 复制）
    - 关闭弹窗后无法再次查看，只能删除重建
    - scopes 不传则默认 ["ocr:read", "ocr:write"]；admin 用户可加 "admin"
    - expires_in_days / expires_at 二选一；都不传 = 永不过期
    """
    # 解析 expires_at
    try:
        expires_at = body.resolve_expires_at()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # scopes 默认值 + admin scope 限制
    if body.scopes is None:
        scopes = ["ocr:read", "ocr:write"]
    else:
        scopes = list(body.scopes)
        if "admin" in scopes and current_user.role != "admin":
            raise HTTPException(
                status_code=403,
                detail="只有 admin 用户的 key 才能包含 'admin' scope",
            )

    # 生成 key
    full_key, key_hash, key_prefix = _generate_api_key()

    api_key = APIKey(
        name=body.name.strip(),
        key_hash=key_hash,
        key_prefix=key_prefix,
        user_id=current_user.id,
        scopes=" ".join(scopes),
        is_active=True,
        expires_at=expires_at,
    )
    db.add(api_key)
    db.commit()
    db.refresh(api_key)

    return _serialize_key(
        api_key,
        username=current_user.username if current_user.role == "admin" else None,
        include_full_key=True,
        full_key=full_key,
    )


@router.get("", summary="列 API keys")
async def list_api_keys(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """列出 API keys。

    - admin 看到所有用户的 key（响应含 user_id / username）
    - 普通用户只看自己的
    - 列表不返回完整 key，只返回 key_prefix
    """
    if current_user.role == "admin":
        rows = db.query(APIKey).order_by(APIKey.created_at.desc()).all()
        # 一次性查用户名避免 N+1
        user_ids = {r.user_id for r in rows}
        user_map = {u.id: u.username for u in db.query(User).filter(User.id.in_(user_ids)).all()}
        return {
            "keys": [
                _serialize_key(r, username=user_map.get(r.user_id, "未知"))
                for r in rows
            ]
        }
    else:
        rows = (
            db.query(APIKey)
            .filter(APIKey.user_id == current_user.id)
            .order_by(APIKey.created_at.desc())
            .all()
        )
        return {"keys": [_serialize_key(r) for r in rows]}


@router.get("/{key_id}", summary="API key 详情")
async def get_api_key(
    key_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取单条 key 详情（不包含完整 key）。"""
    api_key = db.query(APIKey).filter(APIKey.id == key_id).first()
    if not api_key:
        raise HTTPException(status_code=404, detail="API key 不存在")
    if not _can_access_key(current_user, api_key):
        raise HTTPException(status_code=403, detail="无权访问此 key")
    username = None
    if current_user.role == "admin":
        owner = db.query(User).filter(User.id == api_key.user_id).first()
        username = owner.username if owner else "未知"
    return _serialize_key(api_key, username=username)


@router.patch("/{key_id}", summary="修改 API key")
async def update_api_key(
    key_id: int,
    body: APIKeyUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """修改 key 的 name / is_active。

    - 暂不允许改 expires_at（避免"清除"和"不改"的歧义），需要时 DELETE + 重建
    - admin 可改任何 key；普通用户只能改自己的
    """
    api_key = db.query(APIKey).filter(APIKey.id == key_id).first()
    if not api_key:
        raise HTTPException(status_code=404, detail="API key 不存在")
    if not _can_access_key(current_user, api_key):
        raise HTTPException(status_code=403, detail="无权修改此 key")

    if body.name is not None:
        api_key.name = body.name.strip()
    if body.is_active is not None:
        api_key.is_active = body.is_active
    # body.expires_at 暂不处理（前端暂未开放改过期）

    db.commit()
    db.refresh(api_key)

    username = None
    if current_user.role == "admin":
        owner = db.query(User).filter(User.id == api_key.user_id).first()
        username = owner.username if owner else "未知"
    return _serialize_key(api_key, username=username)


@router.delete("/{key_id}", summary="删除（硬删）API key")
async def delete_api_key(
    key_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """硬删除 key（不可恢复）。

    - admin 可删任何 key；普通用户只能删自己的
    - 删除后用该 key 调 MCP 会立即 401
    """
    api_key = db.query(APIKey).filter(APIKey.id == key_id).first()
    if not api_key:
        raise HTTPException(status_code=404, detail="API key 不存在")
    if not _can_access_key(current_user, api_key):
        raise HTTPException(status_code=403, detail="无权删除此 key")

    db.delete(api_key)
    db.commit()
    return {"message": "API key 已删除", "id": key_id}
