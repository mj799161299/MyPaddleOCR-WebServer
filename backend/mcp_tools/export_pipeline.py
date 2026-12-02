"""MCP 工具的清洗/导出管道

与 backend/routers/export.py 共享相同的清洗逻辑：图片路径重写、
display formula 包裹、bare LaTeX 包裹、$ $ 清理等。

文件命名规则与 Web 端保持一致：
- 合并导出 ZIP：<源文件名>.zip（如 合同.zip），包内主文件 <源文件名>.<ext>
- 仅打包**结果 Markdown 真正引用到**的图片，避免无关图片混入
"""
import os
import re
import uuid
import shutil
import zipfile
import logging
from types import SimpleNamespace
from typing import Optional

from config import settings
from services.ocr_service import (
    ExportService,
    _wrap_bare_latex,
    _wrap_display_formulas,
)
from utils.export_helpers import (
    FORMAT_EXT_MAP,
    collect_result_images,
    rewrite_image_tags,
    merge_base_name,
)
from mcp_tools._helpers import (
    get_mcp_export_dir,
    default_export_path,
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


def _as_result_proxy(r: dict) -> SimpleNamespace:
    """把 dict 形式的清洗结果包装成 collect_result_images 需要的对象。"""
    return SimpleNamespace(
        id=r.get("id"),
        user_id=r.get("user_id"),
        image_path=r.get("image_path", ""),
        image_name=r.get("image_name", ""),
        source_filename=r.get("source_filename"),
    )


def _prepare_images(cleaned_results: list[dict], temp_dir: str) -> list[dict]:
    """复制各结果引用到的图片到 temp_dir/imgs/，并返回重写引用后的结果列表。

    只复制 Markdown 真正引用到的图片（避免历史遗留图片混入导出包），
    图片命名与 Markdown 中的引用保持一致（pandoc / Markdown 渲染器均可正常加载）。
    """
    imgs_dir = os.path.join(temp_dir, "imgs")
    prepared = []
    for idx, r in enumerate(cleaned_results):
        md_text = r.get("markdown_text", "")
        mapping, fallback_rel = collect_result_images(
            _as_result_proxy(r), md_text, imgs_dir, idx + 1, settings.UPLOAD_DIR
        )
        prepared.append({**r, "markdown_text": rewrite_image_tags(md_text, mapping, fallback_rel)})
    return prepared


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
    if fmt not in FORMAT_EXT_MAP:
        raise ValueError(
            f"Unsupported format: {fmt}. Supported: {', '.join(FORMAT_EXT_MAP)}"
        )

    ext = FORMAT_EXT_MAP[fmt]
    export_input = _build_export_input(cleaned_results)
    temp_dir = None

    if fmt == "word":
        # Word 导出需要真实图片文件：先落盘并重写引用，再交给 pandoc
        if not shutil.which("pandoc"):
            raise RuntimeError("Word export requires pandoc on PATH")
        temp_dir = os.path.join(get_mcp_export_dir(), f"_tmp_{uuid.uuid4().hex[:8]}")
        os.makedirs(temp_dir, exist_ok=True)
        prepared = _prepare_images(cleaned_results, temp_dir)
        export_input = _build_export_input(prepared)

    output_file = default_export_path(ext)

    try:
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
        else:  # word
            ExportService.export_word(export_input, output_file, image_dir=temp_dir)
    finally:
        if temp_dir:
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
    """多结果合并导出为 ZIP：{<源文件名>.<ext>, imgs/...}。

    - ZIP 内主文件按源文件名命名（上传 PDF 用 PDF 名，多图以第一张为准）
    - imgs/ 目录只包含各结果 Markdown 真正引用到的图片
    """
    fmt = fmt.lower()
    if fmt not in FORMAT_EXT_MAP:
        raise ValueError(
            f"Unsupported format: {fmt}. Supported: {', '.join(FORMAT_EXT_MAP)}"
        )

    ext = FORMAT_EXT_MAP[fmt]
    export_dir = get_mcp_export_dir()
    temp_id = uuid.uuid4().hex[:8]
    temp_dir = os.path.join(export_dir, f"_tmp_{temp_id}")
    os.makedirs(temp_dir, exist_ok=True)

    try:
        if fmt == "word" and not shutil.which("pandoc"):
            raise RuntimeError("Word export requires pandoc on PATH")

        # 图片落盘 + 引用重写（Word 也需要，保证 pandoc 能找到图片）
        prepared = _prepare_images(cleaned_results, temp_dir)
        export_input = _build_export_input(prepared)

        base_name = merge_base_name(
            [_as_result_proxy(r) for r in cleaned_results]
        )
        output_file = os.path.join(temp_dir, f"{base_name}.{ext}")

        if fmt == "markdown":
            content = "\n\n---\n\n".join(r["markdown_text"] for r in export_input)
            with open(output_file, "w", encoding="utf-8") as f:
                f.write(content)
        elif fmt == "html":
            ExportService.export_html(export_input, output_file, wrap_bare=False)
        elif fmt == "json":
            ExportService.export_json(export_input, output_file)
        else:  # word
            ExportService.export_word(export_input, output_file, image_dir=temp_dir)

        # 打包为 ZIP（临时目录之外，避免把 zip 打进自己）
        zip_path = os.path.join(export_dir, f"{base_name}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            for root, _dirs, files in os.walk(temp_dir):
                for fname in files:
                    fpath = os.path.join(root, fname)
                    arc = os.path.relpath(fpath, temp_dir)
                    zipf.write(fpath, arc)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    final_path = zip_path
    if save_path:
        final_path = safe_move(zip_path, save_path)

    return {
        "file_path": final_path,
        "size_bytes": os.path.getsize(final_path),
        "format": "zip",
    }
