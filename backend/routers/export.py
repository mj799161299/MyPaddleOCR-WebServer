"""
导出路由模块
============
提供 OCR 识别结果的导出功能，支持多种格式的单页下载和合并下载。

导出流水线概述：
---------------
1. 【单页导出】 POST /api/export/download
   选择单个结果，清洗 Markdown 内容（移除无效图片、修正路径、清理公式空格），
   按指定格式（markdown / json / html / word）生成临时文件并返回 FileResponse 下载。

2. 【合并导出】 POST /api/export/merge
   选择多个结果，按传入顺序合并所有 markdown 内容（以 "---" 分隔），
   同时将**这些结果实际引用到的** PaddleOCR 提取图片复制到 ZIP 的 imgs/ 目录，
   修正所有图片引用路径为相对路径，最终打包为 ZIP 文件下载。

文件命名规则：
-------------
- 合并导出：ZIP 名 = 上传文件基础名 + ".zip"（如 "合同.zip"），
  包内主文件 = 基础名 + "." + 格式扩展名（如 "合同.md"）
- 单页导出：文件名 = 基础名（含页码后缀）+ "." + 格式扩展名（如 "合同 (第1页).md"）
- 基础名来源：OCRResult.source_filename（上传时的原始文件名，去掉扩展名）；
  PDF 渲染出的所有页共享同一个原 PDF 名，因此整合下载天然以 PDF 名命名；
  上传多张图片时以第一张图片的名称为主。

Markdown 内容清洗流程：
-----------------------
1. 图片路径处理：
   - 优先使用 PaddleOCR 提取的图片（位于 uploads/{user_id}/imgs/{result_id}/）
   - 只复制**该结果 Markdown 真正引用到**的图片，避免历史遗留图片混入压缩包
   - 将提取图片复制到临时目录的 imgs/ 子目录，前缀编号（extracted_001_xxx）
   - 使用正则替换 Markdown 中的图片引用为相对路径
   - 若引用到的提取图片缺失，回退使用源图片（整页渲染），前缀编号（source_001_xxx）
   - 若源图片也不存在，删除所有 <img> 标签

2. LaTeX 公式清洗：
   - 行间公式：去除 "$$ ... $$" 内部的头尾空格（$$ x=y $$ → $$x=y$$）
   - 行内公式：去除 "$ ... $" 内部的头尾空格（$ x=y $ → $x=y$）
   - 使用正则后向否定断言 (?<!\\$) 区分行内公式与货币符号

文件组织：
---------
- 临时目录：exports/{user_id}/{export_id}/（响应发送完毕后自动清理）
- ZIP 包内结构：
  ├── 合同.md                   # 合并后的主文件（按原文件名命名）
  └── imgs/                     # 图片目录（仅本次导出的图片）
      ├── extracted_001_xxx.png # PaddleOCR 提取的图片
      └── source_001_xxx.png    # 源图片（回退方案）
"""

import os
import re
import uuid
import json
import zipfile
import shutil
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from sqlalchemy.orm import Session

from database import get_db
from models.user import User
from models.result import OCRResult
from schemas.result import ExportRequest
from utils.security import get_current_user
from utils.export_helpers import (
    FORMAT_EXT_MAP,
    merge_base_name,
    single_base_name,
    rewrite_image_tags,
    collect_result_images,
    result_images_dir,
)
from services.ocr_service import ExportService, _wrap_bare_latex, _wrap_display_formulas
from config import settings

router = APIRouter(prefix="/api/export", tags=["导出"])
logger = logging.getLogger(__name__)


def get_user_export_dir(user_id: int) -> str:
    """
    获取用户的导出临时目录路径
    ===========================
    用途：根据用户ID创建/返回导出临时目录，所有导出操作的临时文件在此目录下生成。
    目录结构：{EXPORT_DIR}/{user_id}/

    参数：
        user_id (int)：用户ID

    返回值：
        str：用户专属导出目录的绝对路径

    边界处理：
        - 目录不存在时自动创建（exist_ok=True）
    """
    user_dir = os.path.join(settings.EXPORT_DIR, str(user_id))
    os.makedirs(user_dir, exist_ok=True)
    return user_dir


def _get_user_result_images_dir(user_id: int, result_id: int) -> str:
    """
    获取单个结果的 PaddleOCR 提取图片存储目录
    ==========================================
    用途：定位 OCR 识别过程中 PaddleOCR 提取的子图片存储位置。
    PaddleOCR 在识别时会将文档中的图片、表格等元素提取为独立图片保存在此目录。

    目录结构：{UPLOAD_DIR}/{user_id}/imgs/{result_id}/
    """
    return result_images_dir(settings.UPLOAD_DIR, user_id, result_id)


# ============================================================
#  LaTeX 清洗
# ============================================================

_BARE_CMD_UNICODE = {
    '\\Omega': 'Ω', '\\omega': 'ω', '\\mu': 'μ', '\\sigma': 'σ',
    '\\alpha': 'α', '\\beta': 'β', '\\gamma': 'γ', '\\delta': 'δ',
    '\\theta': 'θ', '\\Psi': 'Ψ', '\\psi': 'ψ',
    '\\pm': '±', '\\times': '×', '\\cdot': '·', '\\div': '÷',
    '\\leq': '≤', '\\geq': '≥', '\\neq': '≠', '\\approx': '≈',
    '\\infty': '∞', '\\rightarrow': '→', '\\leftarrow': '←',
    '\\degree': '°', '\\circ': '°',
}


def _replace_bare_cmds(text: str) -> str:
    for cmd, ch in _BARE_CMD_UNICODE.items():
        text = text.replace(cmd, ch)
    return text


def _clean_latex(md_text: str, original: bool) -> str:
    """统一的公式清洗管道（裸命令替换 → display 包裹 → 裸 LaTeX 包裹）。

    original=True 时跳过裸 LaTeX 包裹，保留 PaddleOCR 原始输出。
    """
    md_text = _replace_bare_cmds(md_text)
    md_text = _wrap_display_formulas(md_text)
    if not original:
        md_text = _wrap_bare_latex(md_text)
        md_text = re.sub(r'\$\s+\$', '', md_text)
    return md_text


@router.post("/download", summary="下载当前页")
async def export_single(
    export_data: ExportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    下载当前页（单结果导出）
    ========================
    用途：将当前选中的单个 OCR 结果按指定格式导出为可下载文件。

    导出流水线：
        1. 验证结果归属和状态（必须属于当前用户且已完成）
        2. Markdown 清洗（图片路径修复 + 公式空格清理，详见模块文档注释）
        3. 根据 format 参数调用 ExportService 生成对应格式文件
        4. 返回 FileResponse 直接下载（响应发出后自动清理临时目录）

    输入参数：
        export_data (ExportRequest)：
            - result_ids (List[int])：结果ID列表（此处仅使用第一个）
            - format (str)：导出格式，支持 "markdown" / "json" / "html" / "word"
            - original (bool)：True=保留 PaddleOCR 原始输出

    返回值：
        FileResponse：可直接下载的文件响应
            - Content-Type 根据格式自动设置
            - 文件名：<原文件名>.<扩展名>，如 "合同 (第1页).md"

    权限要求：
        需要登录，只能导出自己的已完成结果。

    边界情况 / 错误处理：
        - 400：没有可导出的结果（result_ids 为空或不存在已完成的结果）
        - 400：不支持的导出格式（不在 [markdown, json, html, word] 中）
        - 500：导出过程中文件操作异常（自动清理临时目录）
    """
    format_type = export_data.format.lower()
    if format_type not in FORMAT_EXT_MAP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的格式: {format_type}"
        )

    # 查询属于当前用户且已完成的 OCR 结果
    results = db.query(OCRResult).filter(
        OCRResult.id.in_(export_data.result_ids),
        OCRResult.user_id == current_user.id,
        OCRResult.status == "completed"
    ).all()

    if not results:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="没有可导出的结果")

    result = results[0]
    original = export_data.original
    ext = FORMAT_EXT_MAP[format_type]

    # ---- 生成导出文件 ----
    export_dir = get_user_export_dir(current_user.id)
    export_id = uuid.uuid4().hex[:8]
    temp_dir = os.path.join(export_dir, export_id)
    os.makedirs(temp_dir, exist_ok=True)

    try:
        md_text = result.markdown_text or ""

        if format_type == "word":
            # Word 导出需要真实的图片文件：复制图片到 temp_dir/imgs/ 并重写引用
            mapping, fallback_rel = collect_result_images(
                result, md_text, os.path.join(temp_dir, "imgs"), 1, settings.UPLOAD_DIR
            )
            md_text = rewrite_image_tags(md_text, mapping, fallback_rel)
        else:
            # 其他格式为单文件导出，不附带图片目录：
            # 源图片存在时把 src 收敛为纯文件名，不存在则删除 <img> 标签
            if os.path.isfile(result.image_path):
                src_name = os.path.basename(result.image_path)
                # 用函数式替换：文件名可能以数字开头（如 "7e7e...png"），
                # 直接拼进 \1...\2 模板会被正则当成 \17 之类的非法组引用
                md_text = re.sub(
                    r'(<img\s+[^>]*src\s*=\s*["\x27])[^"\x27]*(["\x27])',
                    lambda m: f'{m.group(1)}{src_name}{m.group(2)}',
                    md_text,
                    flags=re.IGNORECASE
                )
            else:
                md_text = re.sub(r'<img\s+[^>]*/?>\s*', '', md_text, flags=re.IGNORECASE)

        md_text = _clean_latex(md_text, original)

        export_results = [{
            "image_name": result.image_name,
            "markdown_text": md_text,
            "json_data": result.json_data,
        }]

        base_name = single_base_name(result)
        output_file = os.path.join(temp_dir, f"{base_name}.{ext}")

        if format_type == "markdown":
            ExportService.export_markdown(export_results, output_file)
        elif format_type == "json":
            ExportService.export_json(export_results, output_file)
        elif format_type == "html":
            ExportService.export_html(export_results, output_file, wrap_bare=False)
        else:  # word
            ExportService.export_word(export_results, output_file, image_dir=temp_dir)

        return FileResponse(
            path=output_file,
            media_type={
                "markdown": "text/markdown",
                "json": "application/json",
                "html": "text/html",
                "word": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }[format_type],
            filename=f"{base_name}.{ext}",
            background=BackgroundTask(shutil.rmtree, temp_dir, ignore_errors=True)
        )
    except HTTPException:
        # HTTP 异常直接向上抛出，同时清理临时目录
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    except Exception as e:
        logger.error(f"Export failed: {e}", exc_info=True)
        # 导出失败时清理临时目录，避免残留文件占用磁盘
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"导出失败: {str(e)}")


@router.post("/merge", summary="整合下载（合并所有结果+图片打包ZIP）")
async def export_merge(
    export_data: ExportRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    整合下载（合并所有结果+图片打包ZIP）
    ===================================
    用途：将多个选中的 OCR 结果按传入顺序合并为一个文件，同时将关联图片打包进 ZIP 下载。

    导出流水线（合并模式）：
        1. 查询所有属于当前用户且已完成的结果
        2. 按传入的 result_ids 顺序排列结果（保持前端选择顺序）
        3. 逐个处理每个结果：
           a. 只复制该结果 Markdown **真正引用到**的 PaddleOCR 提取图片
              - 命名 extracted_{序号三位数}_{原文件名}，路径前缀 imgs/
              - 替换 Markdown 中的图片引用为 imgs/ 相对路径
           b. 引用到的提取图缺失 → 回退使用源图片（整页渲染）
              - 命名 source_{序号三位数}_{原文件名}
           c. 两者都没有 → 删除 <img> 标签
           d. LaTeX 公式空格清洗（同单页导出）
        4. 合并所有 Markdown 内容（以 "\n\n---\n\n" 分隔）
        5. 按指定格式生成文件 + 打包 imgs/ 目录为 ZIP
        6. 返回 ZIP FileResponse（响应发出后自动清理临时文件）

    输入参数：
        export_data (ExportRequest)：
            - result_ids (List[int])：结果ID列表（保持前端选择顺序）
            - format (str)：导出格式，支持 "markdown" / "json" / "html" / "word"

    返回值：
        FileResponse：ZIP 文件下载响应
            - Content-Type：application/zip
            - 文件名：<原文件名>.zip，如 "合同.zip"（包内主文件 "合同.md"）

    权限要求：
        需要登录，只能导出自己的已完成结果。

    边界情况 / 错误处理：
        - 400：没有可导出的结果（result_ids 为空或无已完成的结果）
        - 400：不支持的导出格式
        - 500：文件操作异常（自动清理临时目录）
        - 图片去重：同一张图被多个结果引用时，按结果序号加前缀区分
        - 编号前缀：
          * extracted_{idx+1:03d}_xxx.png —— PaddleOCR 提取的子图，编号从 001 开始
          * source_{idx+1:03d}_xxx.png  —— 源图片（整页），编号从 001 开始
    """
    format_type = export_data.format.lower()
    if format_type not in FORMAT_EXT_MAP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的格式: {format_type}"
        )
    ext = FORMAT_EXT_MAP[format_type]

    # 查询属于当前用户且已完成的 OCR 结果
    results = db.query(OCRResult).filter(
        OCRResult.id.in_(export_data.result_ids),
        OCRResult.user_id == current_user.id,
        OCRResult.status == "completed"
    ).all()

    if not results:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="没有可导出的结果")

    # 按传入顺序排列
    # 构建 id → 序号映射，确保结果按前端选择的顺序导出
    id_order = {rid: i for i, rid in enumerate(export_data.result_ids)}
    results.sort(key=lambda r: id_order.get(r.id, 999))
    original = export_data.original

    export_dir = get_user_export_dir(current_user.id)
    export_id = uuid.uuid4().hex[:8]
    temp_dir = os.path.join(export_dir, export_id)
    os.makedirs(temp_dir, exist_ok=True)
    # ZIP 落在用户导出目录下（临时目录之外），文件名带唯一 id 避免并发覆盖
    zip_path = os.path.join(export_dir, f"_zip_{export_id}.zip")

    try:
        merged_content_parts = []
        all_json = []
        imgs_dir = os.path.join(temp_dir, "imgs")

        for idx, result in enumerate(results):
            md_text = result.markdown_text or ""

            # ---- 阶段1：收集并重写图片引用 ----
            mapping, fallback_rel = collect_result_images(
                result, md_text, imgs_dir, idx + 1, settings.UPLOAD_DIR
            )
            md_text = rewrite_image_tags(md_text, mapping, fallback_rel)

            # ---- 阶段2：公式清洗 ----
            md_text = _clean_latex(md_text, original)

            # ---- 阶段3：按格式收集内容 ----
            if format_type == "json":
                all_json.append({
                    "image_name": result.image_name,
                    "markdown_text": md_text,
                    "json_data": result.json_data,
                })
            else:
                merged_content_parts.append(md_text)

        # ---- 生成主文件（按原文件名命名） ----
        base_name = merge_base_name(results)
        output_file = os.path.join(temp_dir, f"{base_name}.{ext}")

        if format_type == "markdown":
            # Markdown 合并：以 "---" 水平分隔线连接各结果
            content = "\n\n---\n\n".join(merged_content_parts)
            with open(output_file, "w", encoding="utf-8") as f:
                f.write(content)
        elif format_type == "json":
            # JSON 格式：所有结果组装为数组，保留结构化数据
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(all_json, f, ensure_ascii=False, indent=2)
        elif format_type == "html":
            ExportService.export_html(
                [{"image_name": results[i].image_name, "markdown_text": merged_content_parts[i]}
                 for i in range(len(results))],
                output_file,
                wrap_bare=False
            )
        else:  # word
            ExportService.export_word(
                [{"image_name": results[i].image_name, "markdown_text": merged_content_parts[i]}
                 for i in range(len(results))],
                output_file,
                image_dir=temp_dir
            )

        # ---- 阶段4：打包为 ZIP ----
        # ZIP_DEFLATED 使用压缩算法减小文件体积
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            for root, _dirs, files in os.walk(temp_dir):
                for file in files:
                    file_path = os.path.join(root, file)
                    # 使用相对路径作为 ZIP 内的路径，保持目录结构
                    arcname = os.path.relpath(file_path, temp_dir)
                    zipf.write(file_path, arcname)

        return FileResponse(
            path=zip_path,
            media_type="application/zip",
            filename=f"{base_name}.zip",
            # 响应发送完毕后删除 ZIP 与临时目录，避免导出目录无限膨胀
            background=BackgroundTask(_cleanup_export_files, zip_path, temp_dir)
        )
    except HTTPException:
        # HTTP 异常直接向上抛出，同时清理已生成的中间文件
        shutil.rmtree(temp_dir, ignore_errors=True)
        if os.path.isfile(zip_path):
            os.remove(zip_path)
        raise
    except Exception as e:
        logger.error(f"Merge export failed: {e}", exc_info=True)
        shutil.rmtree(temp_dir, ignore_errors=True)
        if os.path.isfile(zip_path):
            os.remove(zip_path)
        raise HTTPException(status_code=500, detail=f"导出失败: {str(e)}")
    finally:
        # 无论成功失败，清理临时目录
        # 注意：ZIP 文件已保存到 export_dir 父目录，不会被清理
        shutil.rmtree(temp_dir, ignore_errors=True)


def _cleanup_export_files(zip_path: str, temp_dir: str) -> None:
    """响应发送完毕后清理导出产生的临时文件（ZIP + 临时目录）。"""
    try:
        if zip_path and os.path.isfile(zip_path):
            os.remove(zip_path)
    except Exception as e:
        logger.debug(f"清理导出 ZIP 失败: {e}")
    shutil.rmtree(temp_dir, ignore_errors=True)
