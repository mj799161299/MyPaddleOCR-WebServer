"""MCP 工具的共享辅助函数

供各工具模块复用：service user 查找、文件复制、导出管道执行等。
"""
import os
import re
import base64
import uuid
import shutil
import secrets
import logging
import datetime
from typing import Optional

from config import settings
from database import SessionLocal
from models.user import User
from models.result import OCRResult
from utils.security import get_password_hash

logger = logging.getLogger("mcp.helpers")

# 与 backend/routers/upload.py 保持一致
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
ALLOWED_PDF_EXTENSIONS = {".pdf"}
ALLOWED_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | ALLOWED_PDF_EXTENSIONS


def get_or_create_mcp_user(db) -> User:
    """获取 MCP service account；不存在则创建。

    启动时调用一次，缓存到 lifespan context 中复用。
    """
    username = settings.MCP_USERNAME or "mcp_service"
    user = db.query(User).filter(User.username == username).first()
    if user:
        if not user.is_active:
            user.is_active = True
            db.commit()
        return user

    password = settings.MCP_PASSWORD or secrets.token_urlsafe(16)
    user = User(
        username=username,
        hashed_password=get_password_hash(password),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    if not settings.MCP_PASSWORD:
        # 仅在自动生成时打印一次（用户可复制到 .env 固化）
        logger.warning(
            "Created MCP service user '%s' with auto-generated password: %s\n"
            "Set MCP_PASSWORD in backend/.env to persist this password across restarts.",
            username, password
        )
    else:
        logger.info("Created MCP service user '%s' (using password from .env).", username)
    return user


def validate_extension(filename: str) -> str:
    """校验并返回文件扩展名（小写，含点）；不支持则抛 ValueError。"""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file extension: {ext}. "
            f"Supported: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )
    return ext


def save_uploaded_file(content: bytes, ext: str) -> str:
    """将字节内容保存为 uploads/{mcp_user_id}/{uuid}{ext}，返回绝对路径。"""
    user_id = settings.__dict__.get("MCP_USER_ID") or _ensure_mcp_user_id()
    upload_dir = os.path.join(settings.UPLOAD_DIR, str(user_id))
    os.makedirs(upload_dir, exist_ok=True)
    unique = f"{uuid.uuid4().hex}{ext}"
    file_path = os.path.join(upload_dir, unique)
    with open(file_path, "wb") as f:
        f.write(content)
    return file_path


_MCP_USER_ID_CACHE: Optional[int] = None


def _ensure_mcp_user_id() -> int:
    """stdio fallback：返回 mcp_service 共享 user_id。"""
    global _MCP_USER_ID_CACHE
    if _MCP_USER_ID_CACHE is None:
        db = SessionLocal()
        try:
            user = get_or_create_mcp_user(db)
            _MCP_USER_ID_CACHE = user.id
        finally:
            db.close()
    return _MCP_USER_ID_CACHE


def set_mcp_user_id(user_id: int) -> None:
    """在 lifespan 启动时设置缓存，供 stdio fallback 使用。"""
    global _MCP_USER_ID_CACHE
    _MCP_USER_ID_CACHE = user_id


def get_mcp_user_id() -> int:
    """返回当前 MCP actor 的 user_id。

    - HTTP 模式：API key 拥有者的真实 user_id（per-user 数据隔离）
    - stdio 模式：fallback 到 mcp_service 共享身份

    实现：HTTP 模式由 utils.api_key_auth.get_actor_user_id() 注入 ContextVar；
    stdio 模式 ContextVar 始终为 None，走 fallback 路径。
    """
    try:
        from utils.api_key_auth import get_actor_user_id
        return get_actor_user_id()
    except ImportError:
        # 极端情况：utils.api_key_auth 模块未加载（不应发生）
        return _ensure_mcp_user_id()
    return _ensure_mcp_user_id()


def create_ocr_result_record(
    db,
    image_path: str,
    image_name: str,
    task_id: int = 0,
    source_filename: Optional[str] = None,
) -> OCRResult:
    """在数据库中创建一条 OCRResult 记录。task_id=0 表示独立识别（无 task）。

    source_filename：用户提交时的原始文件名，用于导出时命名（如 "合同.pdf"）。
    """
    result = OCRResult(
        user_id=get_mcp_user_id(),
        task_id=task_id,
        image_path=image_path,
        image_name=image_name,
        source_filename=source_filename or image_name,
        status="processing",
    )
    db.add(result)
    db.commit()
    db.refresh(result)
    return result


def get_result_imgs_dir(result_id: int) -> str:
    """PaddleOCR 提取子图的输出目录：uploads/{user_id}/imgs/{result_id}/"""
    return os.path.join(
        settings.UPLOAD_DIR, str(get_mcp_user_id()), "imgs", str(result_id)
    )


def update_result_completed(db, result: OCRResult, markdown_text: str, json_data: dict) -> None:
    result.markdown_text = markdown_text or ""
    result.json_data = json_data or {}
    result.status = "completed"
    result.error_message = None
    db.commit()


def update_result_failed(db, result: OCRResult, error: str) -> None:
    result.status = "failed"
    result.error_message = error[:2000]  # 截断防止过长
    db.commit()


def get_result_for_user(db, result_id: int) -> Optional[OCRResult]:
    """按 id 查找属于 MCP service user 的 OCRResult。"""
    return db.query(OCRResult).filter(
        OCRResult.id == result_id,
        OCRResult.user_id == get_mcp_user_id(),
    ).first()


def get_results_for_user(db, result_ids: list[int]) -> list[OCRResult]:
    """批量获取属于 MCP service user 的 OCRResult。"""
    if not result_ids:
        return []
    return db.query(OCRResult).filter(
        OCRResult.id.in_(result_ids),
        OCRResult.user_id == get_mcp_user_id(),
    ).all()


def get_mcp_export_dir() -> str:
    """MCP 专用导出目录：exports/mcp/"""
    d = os.path.join(settings.EXPORT_DIR, "mcp")
    os.makedirs(d, exist_ok=True)
    return d


def default_export_path(fmt_ext: str) -> str:
    """生成默认导出文件路径：exports/mcp/{timestamp}_{uuid}.{ext}"""
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join(get_mcp_export_dir(), f"{ts}_{uuid.uuid4().hex[:8]}.{fmt_ext}")


def decode_base64(content_b64: str) -> bytes:
    """校验并解码 base64 字符串为字节。"""
    try:
        return base64.b64decode(content_b64, validate=True)
    except Exception as e:
        raise ValueError(f"Invalid base64 content: {e}")


def split_image_path(file_path: str) -> tuple[str, str]:
    """读取本地文件，返回 (绝对路径, 文件名)。"""
    abs_path = os.path.abspath(file_path)
    if not os.path.isfile(abs_path):
        raise FileNotFoundError(f"File not found: {abs_path}")
    return abs_path, os.path.basename(abs_path)


def sanitize_filename(name: str) -> str:
    """清理文件名中的不安全字符。"""
    name = os.path.basename(name)
    name = re.sub(r"[\\/:*?\"<>|]", "_", name)
    return name[:200] or "upload"


def safe_move(src: str, dst: str) -> str:
    """移动文件到目标位置；目标所在目录会自动创建。"""
    dst_dir = os.path.dirname(os.path.abspath(dst))
    os.makedirs(dst_dir, exist_ok=True)
    # 目标已存在则覆盖
    if os.path.isfile(dst):
        os.remove(dst)
    shutil.move(src, dst)
    return os.path.abspath(dst)
