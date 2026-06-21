"""API Key 模型

每个用户可以创建多个 API key（永久或可过期），用于 MCP HTTP 鉴权。
- key_hash 存 SHA-256 hex（不存明文，DB 泄露也不会泄露 key）
- key_prefix 存前 12 字符（如 mjocr-AbCd12）用于 UI 列表展示（无需反查）
- 完整 key 仅在创建瞬间返回一次（前端用弹窗展示 + 复制）
- 撤销 = 硬删除（DB 干净）
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Boolean, ForeignKey, Index

from database import Base


class APIKey(Base):
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    # 用户给的别名（"My MacBook"、"CI runner" 等）
    name = Column(String(100), nullable=False)
    # SHA-256 hex（64 字符）
    key_hash = Column(String(64), unique=True, nullable=False, index=True)
    # 前 12 字符：mjocr-AbCd12，用于 UI 列表展示
    key_prefix = Column(String(20), nullable=False)
    # 所属用户
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # OAuth2 空格分隔 scope 字符串（如 "ocr:read ocr:write" 或 "ocr:read ocr:write admin"）
    scopes = Column(String(255), default="ocr:read ocr:write", nullable=False)
    # 软开关：true=可用，false=已禁用
    is_active = Column(Boolean, default=True, nullable=False)
    # 最近一次使用时间（仅展示用，不影响鉴权）
    last_used_at = Column(DateTime, nullable=True)
    # 创建时间
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    # 过期时间；NULL = 永不过期。过期 key 在 verify_token 时被拒绝，
    # 但保留在 DB 供审计/清理，不会自动删除。
    expires_at = Column(DateTime, nullable=True)

    def is_expired(self) -> bool:
        """是否已过期。"""
        if self.expires_at is None:
            return False
        return self.expires_at <= datetime.utcnow()


# 联合索引：用户查自己的 key（高频）
Index("ix_api_keys_user_active", APIKey.user_id, APIKey.is_active)
