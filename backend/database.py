from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, declarative_base

from config import settings

# SQLite 并发优化：
#   - check_same_thread=False：允许跨线程使用同一连接（FastAPI/MCP 都需）
#   - timeout=30：跨进程锁等待 30 秒（覆盖 OCR 长任务期间）
engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


# ---- 每个新连接自动应用 SQLite PRAGMA ----
@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, connection_record):
    """新连接建立时设置 SQLite 调优参数。

    设计目标：
    - WAL 模式：reader 与 writer 互不阻塞，并发读写效率最高
    - busy_timeout=30s：跨进程并发写时自动重试等待，覆盖长 OCR 任务
    - synchronous=NORMAL：WAL 模式下安全性等同 FULL，性能更高
    注：foreign_keys 保持默认 OFF——模型中 task_id=0 等历史用法依赖
    SQLite 历史上不强制外键的兼容行为，避免在 db 升级时出现 FK 违例。
    """
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
    finally:
        cursor.close()


def get_db():
    """获取数据库会话"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """初始化数据库表并运行迁移。

    启动时：
    1. 创建表（若不存在）
    2. 检查并强制启用 WAL 模式（旧 db 文件可能仍是 DELETE 模式）
    3. 执行 WAL checkpoint 防止 wal/shm 副文件无限增长
    4. 迁移：添加 ocr_tasks.deleted_at 列（若不存在）
    5. 迁移：添加 ocr_results.source_filename 列（若不存在）
       —— 记录上传时的原始文件名，导出时据此命名（Web 端与 MCP 端共用）
    """
    Base.metadata.create_all(bind=engine)
    with engine.connect() as conn:
        # 强制开启 WAL（即使 -wal 副文件已存在也再次确认）
        conn.execute(text("PRAGMA journal_mode=WAL"))
        # 启动时执行一次 checkpoint + truncate，避免 -wal 文件无限增长
        try:
            conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
        except Exception:
            # 首次启动无 -wal 文件时可能失败，忽略
            pass
        conn.commit()

        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(ocr_tasks)")).fetchall()]
        if 'deleted_at' not in cols:
            conn.execute(text("ALTER TABLE ocr_tasks ADD COLUMN deleted_at DATETIME"))
            conn.commit()

        result_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(ocr_results)")).fetchall()]
        if 'source_filename' not in result_cols:
            conn.execute(text("ALTER TABLE ocr_results ADD COLUMN source_filename VARCHAR(255)"))
            conn.commit()


def get_journal_mode() -> str:
    """读取当前 SQLite journal_mode（用于启动日志展示）。"""
    with engine.connect() as conn:
        return conn.execute(text("PRAGMA journal_mode")).scalar() or "unknown"
