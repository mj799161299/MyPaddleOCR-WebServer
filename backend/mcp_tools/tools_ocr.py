"""OCR 识别工具（3 个工具）

- recognize_file   从本地文件路径识别（绝对路径或相对路径）
- recognize_bytes  从 base64 编码的字节识别（适合无文件系统访问的客户端）
- retry_result     重试失败项
"""
import os
import re
import logging
import traceback
from typing import Optional

from config import settings
from services.ocr_service import OCRService

logger = logging.getLogger("mcp.tools_ocr")

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
ALLOWED_PDF_EXTENSIONS = {".pdf"}
ALLOWED_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | ALLOWED_PDF_EXTENSIONS

PREVIEW_LENGTH = 500


def _render_pdf_pages(file_path: str, output_dir: str, display_base: str = None) -> list[dict]:
    from services.pdf_service import render_pdf_pages
    return render_pdf_pages(file_path, output_dir, display_base=display_base)


def _do_recognize(
    image_path: str,
    image_name: str,
    pdf_pages: Optional[list[dict]] = None,
) -> list[dict]:
    from database import SessionLocal
    from mcp_tools._helpers import (
        create_ocr_result_record,
        get_result_imgs_dir,
        update_result_completed,
        update_result_failed,
    )

    ocr_service = OCRService()
    db = SessionLocal()
    results = []

    if pdf_pages:
        for page in pdf_pages:
            page_name = page["file_name"]
            page_path = page["file_path"]
            # source_filename 用原始 PDF 名，保证导出时 ZIP 以原名命名
            record = create_ocr_result_record(db, page_path, page_name, source_filename=image_name)
            imgs_dir = get_result_imgs_dir(record.id)
            try:
                ocr_result = ocr_service.recognize(page_path, save_images_dir=imgs_dir)
                update_result_completed(
                    db, record,
                    ocr_result.get("markdown_text", ""),
                    ocr_result.get("json_data", {}),
                )
                results.append({
                    "result_id": record.id,
                    "image_name": page_name,
                    "status": "completed",
                    "error_message": None,
                    "markdown_text": ocr_result.get("markdown_text", ""),
                    "json_data": ocr_result.get("json_data", {}),
                })
            except Exception as e:
                update_result_failed(db, record, str(e))
                logger.error("PDF page recognize failed: %s\n%s", e, traceback.format_exc())
                results.append({
                    "result_id": record.id,
                    "image_name": page_name,
                    "status": "failed",
                    "error_message": str(e),
                    "markdown_text": "",
                    "json_data": {},
                })
    else:
        record = create_ocr_result_record(db, image_path, image_name, source_filename=image_name)
        imgs_dir = get_result_imgs_dir(record.id)
        try:
            ocr_result = ocr_service.recognize(image_path, save_images_dir=imgs_dir)
            update_result_completed(
                db, record,
                ocr_result.get("markdown_text", ""),
                ocr_result.get("json_data", {}),
            )
            results.append({
                "result_id": record.id,
                "image_name": image_name,
                "status": "completed",
                "error_message": None,
                "markdown_text": ocr_result.get("markdown_text", ""),
                "json_data": ocr_result.get("json_data", {}),
            })
        except Exception as e:
            update_result_failed(db, record, str(e))
            logger.error("Recognize failed: %s\n%s", e, traceback.format_exc())
            results.append({
                "result_id": record.id,
                "image_name": image_name,
                "status": "failed",
                "error_message": str(e),
                "markdown_text": "",
                "json_data": {},
            })

    db.close()
    return results


def _build_response(results: list[dict], fmt: str = "compact") -> dict:
    if not results:
        return {"count": 0, "results": []}

    summary = []
    for r in results:
        item = {
            "result_id": r["result_id"],
            "image_name": r["image_name"],
            "status": r["status"],
            "error_message": r["error_message"],
        }
        if r["status"] == "completed":
            md = r.get("markdown_text", "") or ""
            item["markdown_preview"] = md[:PREVIEW_LENGTH]
            if len(md) > PREVIEW_LENGTH:
                item["markdown_preview"] += "..."
                item["markdown_truncated"] = True
            item["json_data"] = r.get("json_data", {})
            if fmt == "full":
                item["markdown_text"] = md
        summary.append(item)

    return {
        "count": len(summary),
        "results": summary,
    }


def register_ocr_tools(mcp):
    """注册 OCR 识别类工具。"""

    @mcp.tool(
        name="recognize_file",
        description=(
            "对本地文件（图片或 PDF）执行 OCR 识别。"
            "file_path 是绝对路径或相对于当前工作目录的路径。"
            "支持格式: .jpg/.jpeg/.png/.bmp/.webp/.tif/.tiff/.pdf。"
            "PDF 会逐页识别，每页生成独立 result_id。"
            "返回结果含 result_id、status、markdown_preview（前 500 字符）和 json_data 摘要。"
            "完整 markdown 用 get_result 获取。"
        ),
        tags={"write"},
    )
    def recognize_file(
        file_path: str,
        response_format: str = "compact",
    ) -> dict:
        import shutil
        import uuid
        from mcp_tools._helpers import get_mcp_user_id

        if not file_path or not isinstance(file_path, str):
            return {"error": "file_path must be a non-empty string"}

        abs_path = os.path.abspath(file_path)
        if not os.path.isfile(abs_path):
            return {"error": f"File not found: {abs_path}"}

        ext = os.path.splitext(abs_path)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            return {
                "error": f"Unsupported file extension: {ext}",
                "supported": sorted(ALLOWED_EXTENSIONS),
            }

        image_name = os.path.basename(abs_path)
        try:
            if ext in ALLOWED_PDF_EXTENSIONS:
                user_id = get_mcp_user_id()
                upload_dir = os.path.join(settings.UPLOAD_DIR, str(user_id))
                os.makedirs(upload_dir, exist_ok=True)
                pdf_dst = os.path.join(upload_dir, f"{uuid.uuid4().hex}{ext}")
                shutil.copy2(abs_path, pdf_dst)
                # 页显示名用原始 PDF 名（去掉扩展名），便于识别与导出
                pdf_pages = _render_pdf_pages(
                    pdf_dst, upload_dir, display_base=os.path.splitext(image_name)[0]
                )
                results = _do_recognize(pdf_dst, image_name, pdf_pages=pdf_pages)
            else:
                user_id = get_mcp_user_id()
                upload_dir = os.path.join(settings.UPLOAD_DIR, str(user_id))
                os.makedirs(upload_dir, exist_ok=True)
                img_dst = os.path.join(upload_dir, f"{uuid.uuid4().hex}{ext}")
                shutil.copy2(abs_path, img_dst)
                results = _do_recognize(img_dst, image_name)
        except Exception as e:
            logger.error("recognize_file failed: %s\n%s", e, traceback.format_exc())
            return {"error": f"Recognition failed: {e}"}

        return _build_response(results, fmt=response_format)

    @mcp.tool(
        name="recognize_bytes",
        description=(
            "对 base64 编码的文件字节执行 OCR 识别。"
            "适用于没有本地文件系统访问权限的 MCP 客户端（如 web-based 客户端）。"
            "filename 须含扩展名以判断类型。"
            "其余行为同 recognize_file。"
        ),
        tags={"write"},
    )
    def recognize_bytes(
        content_base64: str,
        filename: str,
        response_format: str = "compact",
    ) -> dict:
        from mcp_tools._helpers import decode_base64, save_uploaded_file

        if not content_base64 or not filename:
            return {"error": "content_base64 and filename are required"}

        try:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in ALLOWED_EXTENSIONS:
                return {
                    "error": f"Unsupported file extension: {ext}",
                    "supported": sorted(ALLOWED_EXTENSIONS),
                }
            content = decode_base64(content_base64)
            if len(content) > settings.MAX_FILE_SIZE:
                return {"error": f"Content too large: {len(content)} bytes (max {settings.MAX_FILE_SIZE})"}

            image_path = save_uploaded_file(content, ext)
        except (ValueError, Exception) as e:
            return {"error": str(e)}

        try:
            if ext in ALLOWED_PDF_EXTENSIONS:
                upload_dir = os.path.dirname(image_path)
                pdf_pages = _render_pdf_pages(
                    image_path, upload_dir, display_base=os.path.splitext(filename)[0]
                )
                results = _do_recognize(image_path, filename, pdf_pages=pdf_pages)
            else:
                results = _do_recognize(image_path, filename)
        except Exception as e:
            logger.error("recognize_bytes failed: %s\n%s", e, traceback.format_exc())
            return {"error": f"Recognition failed: {e}"}

        return _build_response(results, fmt=response_format)

    @mcp.tool(
        name="retry_result",
        description=(
            "对失败的 OCR 结果重新执行识别。"
            "返回 status: processing（已重新提交）或 failed（仍失败）。"
        ),
        tags={"write"},
    )
    def retry_result(result_id: int) -> dict:
        from database import SessionLocal
        from mcp_tools._helpers import get_result_for_user, get_result_imgs_dir

        db = SessionLocal()
        try:
            result = get_result_for_user(db, result_id)
            if not result:
                return {"error": f"Result {result_id} not found or not accessible"}
            if result.status == "completed":
                return {
                    "result_id": result_id,
                    "status": "completed",
                    "note": "Already completed, no retry needed",
                }

            result.status = "processing"
            result.error_message = None
            db.commit()

            imgs_dir = get_result_imgs_dir(result.id)
            try:
                ocr_service = OCRService()
                ocr_result = ocr_service.recognize(result.image_path, save_images_dir=imgs_dir)
                result.markdown_text = ocr_result.get("markdown_text", "")
                result.json_data = ocr_result.get("json_data", {})
                result.status = "completed"
                db.commit()
                return {
                    "result_id": result_id,
                    "status": "completed",
                    "markdown_preview": (result.markdown_text or "")[:PREVIEW_LENGTH],
                }
            except Exception as e:
                result.status = "failed"
                result.error_message = str(e)[:2000]
                db.commit()
                logger.error("retry_result failed: %s\n%s", e, traceback.format_exc())
                return {
                    "result_id": result_id,
                    "status": "failed",
                    "error": str(e),
                }
        finally:
            db.close()
