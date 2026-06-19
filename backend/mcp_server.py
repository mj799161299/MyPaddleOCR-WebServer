"""OCR 工具 MCP 服务器入口

让 Claude Desktop / VSCode / Cursor 等 MCP 客户端通过 stdio（默认）
或 HTTP（--http）传输直接调用 OCR 识别和多格式导出能力。

启动方式：
  - stdio: python -m mcp_server
  - HTTP:  python -m mcp_server --http [--host 127.0.0.1] [--port 8001]

依赖：fastmcp>=2.0

架构：
  - lifespan 启动时创建 MCP service user（设置 MCP_USERNAME/.env，否则自动生成密码）
  - 所有工具调用均以该用户身份执行（user 角色，权限隔离清晰）
  - 工具直接调用 services.ocr_service 和 database，不走 HTTP 层
"""
import os
import sys
import argparse
import logging
import secrets
from contextlib import asynccontextmanager

# 确保 backend 目录在 sys.path（支持 `python -m mcp_server` 启动）
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from config import settings  # noqa: E402
from database import Base, SessionLocal, get_journal_mode, init_db  # noqa: E402
from models.user import User  # noqa: E402
# 导入所有模型以确保 SQLAlchemy metadata 注册完整（外键依赖）
import models.task  # noqa: E402, F401
import models.result  # noqa: E402, F401
import models.invitation_code  # noqa: E402, F401
from utils.security import get_password_hash  # noqa: E402

# ---- 日志配置 ----
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,  # MCP stdio 模式必须输出到 stderr，stdout 用于协议通信
)
logger = logging.getLogger("mcp.server")


# ---- MCP service user 初始化 ----
def _ensure_mcp_user() -> int:
    """确保 MCP service user 存在并返回其 id。

    启动时调用一次，缓存到 lifespan context。
    """
    # MCP 进程独立运行，需先初始化数据库（创建表/运行迁移）
    init_db()
    logger.info("SQLite journal_mode: %s (concurrent-safe)", get_journal_mode())

    username = settings.MCP_USERNAME or "mcp_service"
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if user:
            if not user.is_active:
                user.is_active = True
                db.commit()
            logger.info("MCP service user '%s' (id=%d) ready.", username, user.id)
            return user.id

        # 用户不存在则创建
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
            logger.warning(
                "Created MCP service user '%s' (id=%d) with auto-generated password: %s",
                username, user.id, password,
            )
            logger.warning(
                "Set MCP_PASSWORD in backend/.env to persist this password across restarts."
            )
        else:
            logger.info("Created MCP service user '%s' (id=%d) from .env password.", username, user.id)
        return user.id
    finally:
        db.close()


# ---- FastMCP 服务器实例 ----
def _create_mcp_server():
    """创建并配置 FastMCP 服务器。

    使用 try-import 以便在没有安装 fastmcp 时给出友好错误提示。
    """
    try:
        from fastmcp import FastMCP
    except ImportError:
        logger.error(
            "fastmcp not installed. Run: pip install fastmcp>=2.0\n"
            "Or: pip install -r requirements.txt"
        )
        sys.exit(1)

    @asynccontextmanager
    async def lifespan(server):
        """服务器启动/关闭时的钩子。

        - 启动：创建/获取 MCP service user
        - 关闭：无需清理（service user 持久化保留）
        """
        logger.info("MCP server starting...")
        mcp_user_id = _ensure_mcp_user()
        # 缓存到 mcp_tools._helpers 以便工具使用
        from mcp_tools import _helpers
        _helpers.set_mcp_user_id(mcp_user_id)
        logger.info("MCP server ready (service user_id=%d).", mcp_user_id)
        try:
            yield {"mcp_user_id": mcp_user_id}
        finally:
            logger.info("MCP server stopped.")

    mcp = FastMCP(
        name="ocr-web",
        instructions=(
            "OCR 扫描工具 MCP 服务器。基于 PaddleOCR-VL 提供图片/PDF 文字识别能力，"
            "支持 markdown / html / json / word 多种格式导出。"
            "\n\n"
            "典型工作流：\n"
            "1. 调用 ocr_status 确认 OCR 服务在线\n"
            "2. 调用 recognize_file / recognize_bytes 识别图片或 PDF\n"
            "3. 调用 get_result 获取完整识别结果（markdown + json）\n"
            "4. 调用 export_markdown / export_html / export_json / export_word 导出所需格式\n"
            "5. 或调用 export_zip 一次导出多结果打包"
        ),
        lifespan=lifespan,
    )

    # 注册所有工具
    from mcp_tools.tools_status import register_status_tools
    from mcp_tools.tools_ocr import register_ocr_tools
    from mcp_tools.tools_export import register_export_tools

    register_status_tools(mcp)
    register_ocr_tools(mcp)
    register_export_tools(mcp)

    logger.info("Registered 11 MCP tools: ocr_status, get_result, list_recent_results, "
                "list_recent_tasks, recognize_file, recognize_bytes, retry_result, "
                "export_markdown, export_html, export_json, export_word, export_zip")
    return mcp


# 模块级 server 实例（fastmcp 默认约定）
mcp = _create_mcp_server()


# ---- 入口 ----
def main():
    parser = argparse.ArgumentParser(
        description="OCR 工具 MCP 服务器（stdio / HTTP）",
    )
    parser.add_argument(
        "--http", action="store_true",
        help="使用 Streamable HTTP 传输（默认 stdio）",
    )
    parser.add_argument(
        "--host", default=settings.MCP_HTTP_HOST,
        help=f"HTTP 模式监听地址（默认 {settings.MCP_HTTP_HOST}）",
    )
    parser.add_argument(
        "--port", type=int, default=settings.MCP_HTTP_PORT,
        help=f"HTTP 模式监听端口（默认 {settings.MCP_HTTP_PORT}）",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="启用 DEBUG 级别日志",
    )
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    if args.http:
        logger.info("Starting MCP server in HTTP mode at http://%s:%d", args.host, args.port)
        mcp.run(transport="http", host=args.host, port=args.port)
    else:
        logger.info("Starting MCP server in stdio mode (for Claude Desktop / VSCode / Cursor)")
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
