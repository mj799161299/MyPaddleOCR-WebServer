"""MCP 工具的清洗/导出管道

与 backend/routers/export.py 共享相同的清洗逻辑：图片路径重写、
display formula 包裹、bare LaTeX 包裹、$ $ 清理等。
"""
import os
import re
import uuid
import shutil
import zipfile
import logging
from typing import Optional

from config import settings
from services.ocr_service import (
    ExportService,
    _wrap_bare_latex,
    _wrap_display_formulas,
)
from mcp_tools._helpers import (
    get_mcp_export_dir,
    default_export_path,
    get_mcp_user_id,
    safe_move,
)

logger = logging.getLogger("mcp.export_pipeline")

# 与 backend/routers/export.py 中的 _BARE_CMD_UNICODE 一致
_BARE_CMD_UNICODE = {
    "\\Omega": "Ω", "\\omega": "ω", "\\mu": "μ", "\\sigma": "σ",
    "\\alpha": "α", "\\beta": "β", "\\gamma": "γ", "\\delta": "δ",
    "\\theta": "θ", "\\Psi": "Ψ", "\\psi": "ψ",
    "\\pm": "±", "\\times": "×", "\\cdot": "·", "\\div": "÷",
    "\\leq": "≤", "\\geq": "≥", "\\neq": "≠", "\\approx": "≈",
    "\\infty": "∞", "\\rightarrow": "→", "\\leftarrow": "←",
    "\\degree": "°", "\\circ": "°",
}


def _replace_bare_cmds(text: str) -> str:
    for cmd, ch in _BARE_CMD_UNICODE.items():
        text = text.replace(cmd, ch)
    return text


def clean_markdown(md_text: str, original: bool) -> str:
    """与 routers/export.py 一致的清洗管道。

    original=False → 应用完整清洗（推荐给 LLM 阅读）
    original=True  → 跳过 _wrap_bare_latex 和 $ $ 清理（保留 PaddleOCR 原始输出）
    """
    if not md_text:
        return ""
    text = _replace_bare_cmds(md_text)
    text = _wrap_display_formulas(text)
    if not original:
        text = _wrap_bare_latex(text)
        text = re.sub(r"\$\s+\$", "", text)
    return text


def _build_export_input(cleaned_results: list[dict]) -> list[dict]:
    """构造 ExportService 期望的输入格式。"""
    return [
        {
            "image_name": r.get("image_name", ""),
            "markdown_text": r.get("markdown_text", ""),
            "json_data": r.get("json_data", {}),
        }
        for r in cleaned_results
    ]


def _prepare_temp_dir_with_images(cleaned_results: list[dict]) -> tuple[str, str]:
    """为 export_word / export_zip 创建临时目录并复制 PaddleOCR 提取的图片。

    Returns:
        (temp_dir, imgs_dir) — temp_dir 是 export_word 的 image_dir；imgs_dir 是图片子目录
    """
    export_dir = get_mcp_export_dir()
    temp_id = uuid.uuid4().hex[:8]
    temp_dir = os.path.join(export_dir, f"_tmp_{temp_id}")
    imgs_dir = os.path.join(temp_dir, "imgs")
    os.makedirs(temp_dir, exist_ok=True)

    for r in cleaned_results:
        rid = r.get("id")
        result_imgs_dir = os.path.join(
            settings.UPLOAD_DIR, str(get_mcp_user_id()), "imgs", str(rid)
        )
        if not os.path.isdir(result_imgs_dir):
            continue
        for fname in os.listdir(result_imgs_dir):
            src = os.path.join(result_imgs_dir, fname)
            if not os.path.isfile(src):
                continue
            dst = os.path.join(imgs_dir, f"r{rid}_{fname}")
            shutil.copy2(src, dst)
    return temp_dir, imgs_dir


def export_single(
    fmt: str,
    cleaned_results: list[dict],
    save_path: Optional[str] = None,
) -> dict:
    """统一单页/单结果导出入口。

    Args:
        fmt: "markdown" | "html" | "json" | "word"
        cleaned_results: list of dicts with image_name, markdown_text, json_data, id
        save_path: optional target file path; None → write to exports/mcp/

    Returns:
        {"file_path": abs_path, "size_bytes": int, "format": str}
    """
    fmt = fmt.lower()
    ext_map = {"markdown": "md", "html": "html", "json": "json", "word": "docx"}
    if fmt not in ext_map:
        raise ValueError(f"Unsupported format: {fmt}. Supported: {', '.join(ext_map)}")

    ext = ext_map[fmt]
    output_file = default_export_path(ext)
    export_input = _build_export_input(cleaned_results)

    if fmt == "markdown":
        content = "\n\n---\n\n".join(
            r["markdown_text"] for r in export_input if r.get("markdown_text")
        )
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(content)
    elif fmt == "html":
        ExportService.export_html(export_input, output_file, wrap_bare=False)
    elif fmt == "json":
        ExportService.export_json(export_input, output_file)
    elif fmt == "word":
        if not shutil.which("pandoc"):
            raise RuntimeError("Word export requires pandoc on PATH")
        temp_dir, _ = _prepare_temp_dir_with_images(cleaned_results)
        try:
            ExportService.export_word(export_input, output_file, image_dir=temp_dir)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    final_path = output_file
    if save_path:
        final_path = safe_move(output_file, save_path)

    return {
        "file_path": final_path,
        "size_bytes": os.path.getsize(final_path),
        "format": ext,
    }


def export_merged_zip(
    fmt: str,
    cleaned_results: list[dict],
    save_path: Optional[str] = None,
) -> dict:
    """多结果合并导出为 ZIP：{ocr_result.{ext}, imgs/...}。"""
    fmt = fmt.lower()
    ext_map = {"markdown": "md", "html": "html", "json": "json", "word": "docx"}
    if fmt not in ext_map:
        raise ValueError(f"Unsupported format: {fmt}. Supported: {', '.join(ext_map)}")

    ext = ext_map[fmt]
    export_dir = get_mcp_export_dir()
    temp_id = uuid.uuid4().hex[:8]
    temp_dir = os.path.join(export_dir, f"_tmp_{temp_id}")
    os.makedirs(temp_dir, exist_ok=True)

    export_input = _build_export_input(cleaned_results)
    output_file = os.path.join(temp_dir, f"ocr_result.{ext}")

    if fmt == "markdown":
        content = "\n\n---\n\n".join(r["markdown_text"] for r in export_input)
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(content)
    elif fmt == "html":
        ExportService.export_html(export_input, output_file, wrap_bare=False)
    elif fmt == "json":
        ExportService.export_json(export_input, output_file)
    elif fmt == "word":
        if not shutil.which("pandoc"):
            raise RuntimeError("Word export requires pandoc on PATH")
        imgs_dir, _ = _prepare_temp_dir_with_images(cleaned_results)
        try:
            ExportService.export_word(export_input, output_file, image_dir=imgs_dir)
        finally:
            shutil.rmtree(imgs_dir, ignore_errors=True)

    # 打包为 ZIP
    zip_path = os.path.join(export_dir, f"ocr_results_{temp_id}.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        for root, _, files in os.walk(temp_dir):
            for fname in files:
                fpath = os.path.join(root, fname)
                arc = os.path.relpath(fpath, temp_dir)
                zipf.write(fpath, arc)

    shutil.rmtree(temp_dir, ignore_errors=True)

    final_path = zip_path
    if save_path:
        final_path = safe_move(zip_path, save_path)

    return {
        "file_path": final_path,
        "size_bytes": os.path.getsize(final_path),
        "format": "zip",
    }
