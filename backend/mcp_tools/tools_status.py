"""状态检查与结果读取工具（4 个工具）

- ocr_status         检查 OCR 推理服务（llama-cpp-server）是否在线
- get_result         获取单条结果的完整 markdown + json
- list_recent_results 列出最近识别结果
- list_recent_tasks  列出最近 OCR 任务
"""
import logging
from typing import Optional

from services.ocr_service import OCRService

logger = logging.getLogger("mcp.tools_status")


def register_status_tools(mcp):
    """注册状态/读取类工具到 FastMCP server。"""

    @mcp.tool(
        name="ocr_status",
        description=(
            "检查 OCR 推理服务（llama-cpp-server）是否在线。"
            "调用 OCR 识别前应先调用此工具确认服务可用。"
            "返回 status: online | offline | error。"
        ),
        tags={"read"},
    )
    def ocr_status() -> dict:
        return OCRService.check_server()

    @mcp.tool(
        name="get_result",
        description=(
            "根据 result_id 获取完整的 OCR 识别结果，包含 markdown_text 和 json_data。"
            "仅返回属于 MCP service user 的结果。"
            "若 result_id 不存在或不属于当前用户，返回错误。"
        ),
        tags={"read"},
    )
    def get_result(result_id: int) -> dict:
        from database import SessionLocal
        from mcp_tools._helpers import get_result_for_user

        db = SessionLocal()
        try:
            result = get_result_for_user(db, result_id)
            if not result:
                return {
                    "error": f"Result {result_id} not found or not accessible",
                    "result_id": result_id,
                }
            return {
                "id": result.id,
                "image_name": result.image_name,
                "status": result.status,
                "error_message": result.error_message,
                "created_at": result.created_at.isoformat() if result.created_at else None,
                "markdown_text": result.markdown_text or "",
                "json_data": result.json_data or {},
            }
        finally:
            db.close()

    @mcp.tool(
        name="list_recent_results",
        description=(
            "列出最近 OCR 识别结果（默认 20 条，按创建时间倒序）。"
            "可选 status_filter 过滤状态（completed / failed / processing）。"
            "返回的结果是摘要信息（不含 markdown_text），用 get_result 获取完整内容。"
        ),
        tags={"read"},
    )
    def list_recent_results(
        limit: int = 20,
        status_filter: Optional[str] = None,
    ) -> dict:
        from sqlalchemy import desc
        from database import SessionLocal
        from models.result import OCRResult
        from mcp_tools._helpers import get_mcp_user_id

        limit = max(1, min(limit, 100))
        db = SessionLocal()
        try:
            q = db.query(OCRResult).filter(OCRResult.user_id == get_mcp_user_id())
            if status_filter:
                q = q.filter(OCRResult.status == status_filter)
            rows = q.order_by(desc(OCRResult.created_at)).limit(limit).all()
            return {
                "count": len(rows),
                "results": [
                    {
                        "id": r.id,
                        "image_name": r.image_name,
                        "status": r.status,
                        "error_message": (r.error_message[:120] if r.error_message else None),
                        "created_at": r.created_at.isoformat() if r.created_at else None,
                        "markdown_preview": (r.markdown_text or "")[:200],
                    }
                    for r in rows
                ],
            }
        finally:
            db.close()

    @mcp.tool(
        name="list_recent_tasks",
        description=(
            "列出最近 OCR 任务（默认 10 条）。"
            "每个任务包含进度信息（total_images, processed_images）。"
        ),
        tags={"read"},
    )
    def list_recent_tasks(limit: int = 10) -> dict:
        from sqlalchemy import desc
        from database import SessionLocal
        from models.task import OCRTask
        from mcp_tools._helpers import get_mcp_user_id

        limit = max(1, min(limit, 50))
        db = SessionLocal()
        try:
            rows = (
                db.query(OCRTask)
                .filter(
                    OCRTask.user_id == get_mcp_user_id(),
                    OCRTask.deleted_at.is_(None),
                )
                .order_by(desc(OCRTask.created_at))
                .limit(limit)
                .all()
            )
            return {
                "count": len(rows),
                "tasks": [
                    {
                        "id": t.id,
                        "status": t.status,
                        "total_images": t.total_images,
                        "processed_images": t.processed_images,
                        "created_at": t.created_at.isoformat() if t.created_at else None,
                    }
                    for t in rows
                ],
            }
        finally:
            db.close()
