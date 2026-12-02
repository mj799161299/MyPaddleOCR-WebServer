from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship
from database import Base


class OCRResult(Base):
    __tablename__ = "ocr_results"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("ocr_tasks.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    image_path = Column(String(500), nullable=False)
    image_name = Column(String(255), nullable=False)
    # 上传时的原始文件名（如 "合同.pdf" / "扫描件.jpg"）。
    # PDF 渲染后的每一页共享同一个原 PDF 名，导出时用它给压缩包命名。
    source_filename = Column(String(255), nullable=True)
    markdown_text = Column(Text, default="")
    json_data = Column(JSON, default=dict)
    status = Column(String(20), default="pending")  # pending, completed, failed
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # 关联
    user = relationship("User")
    task = relationship("OCRTask", back_populates="results")
