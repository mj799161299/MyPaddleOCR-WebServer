"""导出工具（4 个工具 + 1 个合并）

- export_markdown   导出为 .md
- export_html       导出为 .html（带 KaTeX）
- export_json       导出为 .json（含 json_data）
- export_word       导出为 .docx（通过 pandoc）
- export_zip        多结果合并为 .zip
"""
import os
import logging
from typing import Optional

from mcp_tools._helpers import (
    default_export_path,
    get_results_for_user,
)
from mcp_tools.export_pipeline import clean_markdown, export_single, export_merged_zip
from database import SessionLocal

logger = logging.getLogger("mcp.tools_export")


def _build_cleaned_results(db, result_ids: list[int], original: bool) -> tuple[list[dict], Optional[dict]]:
    """根据 result_ids 加载记录并应用清洗管道。"""
    if not result_ids:
        return [], {"error": "result_ids must be a non-empty list"}

    records = get_results_for_user(db, result_ids)
    found_ids = {r.id for r in records}
    missing = [rid for rid in result_ids if rid not in found_ids]
    if missing:
        return [], {
            "error": f"Results not found or not accessible: {missing}",
            "accessible_ids": sorted(found_ids),
        }

    failed = [r for r in records if r.status != "completed"]
    if failed:
        return [], {
            "error": "Some results are not completed yet and cannot be exported",
            "not_completed": [{"result_id": r.id, "status": r.status} for r in failed],
        }

    cleaned = []
    for r in records:
        cleaned.append({
            "id": r.id,
            "user_id": r.user_id,
            "image_path": r.image_path,
            "image_name": r.image_name,
            "source_filename": getattr(r, "source_filename", None),
            "markdown_text": clean_markdown(r.markdown_text or "", original=original),
            "json_data": r.json_data or {},
        })
    return cleaned, None


def register_export_tools(mcp):
    """注册导出类工具。"""

    @mcp.tool(
        name="export_markdown",
        description=(
            "将 OCR 结果导出为 Markdown 文件。"
            "result_ids 是要导出的 result_id 列表（>=1 个）。"
            "original=False → 应用公式清洗（推荐 LLM 阅读）；"
            "original=True  → 保留 PaddleOCR 原始输出。"
            "save_path 可选：提供则写入该路径，不提供则写入默认目录（exports/mcp/）。"
            "返回 {file_path, size_bytes, format}。"
        ),
        tags={"write"},
    )
    def export_markdown(
        result_ids: list[int],
        original: bool = False,
        save_path: Optional[str] = None,
    ) -> dict:
        db = SessionLocal()
        try:
            cleaned, err = _build_cleaned_results(db, result_ids, original)
            if err:
                return err
            return export_single("markdown", cleaned, save_path=save_path)
        except Exception as e:
            logger.exception("export_markdown failed")
            return {"error": f"Export failed: {e}"}
        finally:
            db.close()

    @mcp.tool(
        name="export_html",
        description=(
            "将 OCR 结果导出为 HTML 文件（带 KaTeX CDN 数学公式渲染）。"
            "参数同 export_markdown。"
        ),
        tags={"write"},
    )
    def export_html(
        result_ids: list[int],
        original: bool = False,
        save_path: Optional[str] = None,
    ) -> dict:
        db = SessionLocal()
        try:
            cleaned, err = _build_cleaned_results(db, result_ids, original)
            if err:
                return err
            return export_single("html", cleaned, save_path=save_path)
        except Exception as e:
            logger.exception("export_html failed")
            return {"error": f"Export failed: {e}"}
        finally:
            db.close()

    @mcp.tool(
        name="export_json",
        description=(
            "将 OCR 结果导出为 JSON 文件（含 markdown_text 和结构化 json_data）。"
            "参数同 export_markdown。注意 JSON 格式不支持 original 选项（始终为原始数据）。"
        ),
        tags={"write"},
    )
    def export_json(
        result_ids: list[int],
        save_path: Optional[str] = None,
    ) -> dict:
        db = SessionLocal()
        try:
            records = get_results_for_user(db, result_ids)
            found_ids = {r.id for r in records}
            missing = [rid for rid in result_ids if rid not in found_ids]
            if missing:
                return {
                    "error": f"Results not found or not accessible: {missing}",
                    "accessible_ids": sorted(found_ids),
                }
            failed = [r for r in records if r.status != "completed"]
            if failed:
                return {
                    "error": "Some results are not completed yet and cannot be exported",
                    "not_completed": [{"result_id": r.id, "status": r.status} for r in failed],
                }
            cleaned = [
                {
                    "id": r.id,
                    "user_id": r.user_id,
                    "image_path": r.image_path,
                    "image_name": r.image_name,
                    "source_filename": getattr(r, "source_filename", None),
                    "markdown_text": r.markdown_text or "",
                    "json_data": r.json_data or {},
                }
                for r in records
            ]
            return export_single("json", cleaned, save_path=save_path)
        except Exception as e:
            logger.exception("export_json failed")
            return {"error": f"Export failed: {e}"}
        finally:
            db.close()

    @mcp.tool(
        name="export_word",
        description=(
            "将 OCR 结果导出为 Word .docx 文件（通过 pandoc HTML→DOCX 转换）。"
            "需要系统已安装 pandoc（PATH 中可执行 pandoc 命令）。"
            "参数同 export_markdown。"
        ),
        tags={"write"},
    )
    def export_word(
        result_ids: list[int],
        original: bool = False,
        save_path: Optional[str] = None,
    ) -> dict:
        import shutil
        if not shutil.which("pandoc"):
            return {
                "error": "pandoc not found on PATH. Install from https://pandoc.org/installing.html",
            }
        db = SessionLocal()
        try:
            cleaned, err = _build_cleaned_results(db, result_ids, original)
            if err:
                return err
            return export_single("word", cleaned, save_path=save_path)
        except Exception as e:
            logger.exception("export_word failed")
            return {"error": f"Export failed: {e}"}
        finally:
            db.close()

    @mcp.tool(
        name="export_zip",
        description=(
            "将多个 OCR 结果合并导出为 ZIP 压缩包（{<源文件名>.<ext>, imgs/...}）。"
            "ZIP 与包内主文件按上传时的原始文件名命名（PDF 用 PDF 名，多张图片以第一张为准）；"
            "imgs/ 只包含结果 Markdown 实际引用到的图片。"
            "format 可选: markdown / html / json / word。"
            "参数同 export_markdown。"
        ),
        tags={"write"},
    )
    def export_zip(
        result_ids: list[int],
        format: str = "markdown",
        original: bool = False,
        save_path: Optional[str] = None,
    ) -> dict:
        import shutil
        if format == "word" and not shutil.which("pandoc"):
            return {
                "error": "pandoc not found on PATH. Install from https://pandoc.org/installing.html",
            }
        db = SessionLocal()
        try:
            cleaned, err = _build_cleaned_results(db, result_ids, original)
            if err:
                return err
            return export_merged_zip(format, cleaned, save_path=save_path)
        except Exception as e:
            logger.exception("export_zip failed")
            return {"error": f"Export failed: {e}"}
        finally:
            db.close()
