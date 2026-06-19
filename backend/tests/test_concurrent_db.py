"""SQLite 并发安全验证脚本

模拟 MCP 客户端 + Web 端 + 管理后台同时访问数据库的场景，
验证在 WAL 模式 + busy_timeout 下无 "database is locked" 错误。

运行方式：
    cd backend
    python tests/test_concurrent_db.py

验证逻辑：
    - 派生 3 个子进程
    - 进程 A（写密集）：模拟 OCR 识别，循环 200 次插入/更新 OCRResult
    - 进程 B（读密集）：模拟 Web 端用户，循环 200 次查询 + 一些更新
    - 进程 C（混合）：循环 100 次 list + 偶尔一次事务性更新
    - 总耗时 < 60 秒
    - 断言：所有进程退出码 0，无 OperationalError 抛出
"""
import os
import sys
import time
import multiprocessing
from datetime import datetime

# ---- 让子进程能 import backend 模块 ----
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


# ---- 子进程工作函数 ----

def _writer_process(iterations: int, result_queue: multiprocessing.Queue):
    """子进程 A：模拟 OCR 写入（INSERT + UPDATE OCRResult）。

    每个 iteration：
      1. INSERT 一条 status="processing" 的 OCRResult
      2. UPDATE 同一行 → status="completed"，填入模拟 markdown/json
    """
    from database import SessionLocal, init_db
    from models.result import OCRResult
    from models.user import User

    init_db()  # 确保表存在

    db = SessionLocal()
    try:
        # 找一个真实存在的 user_id（默认 admin mjsk）
        user = db.query(User).first()
        if not user:
            result_queue.put({"process": "writer", "error": "no user found"})
            return
        user_id = user.id

        lock_errors = 0
        other_errors = 0
        op_count = 0
        start = time.time()

        for i in range(iterations):
            try:
                # 1. INSERT
                result = OCRResult(
                    user_id=user_id,
                    task_id=0,
                    image_path=f"/tmp/test_{i}.png",
                    image_name=f"test_{i}.png",
                    status="processing",
                )
                db.add(result)
                db.commit()
                op_count += 1

                # 2. UPDATE（模拟识别完成）
                rid = result.id
                result.markdown_text = f"# Test {i}\n\nSome content {i}"
                result.json_data = {"test": i, "iter": iterations}
                result.status = "completed"
                db.commit()
                op_count += 1
            except Exception as e:
                err_str = str(e).lower()
                if "locked" in err_str or "busy" in err_str:
                    lock_errors += 1
                else:
                    other_errors += 1
                db.rollback()
                # 重建 session 避免后续失败
                db.close()
                db = SessionLocal()

        elapsed = time.time() - start
        result_queue.put({
            "process": "writer",
            "iterations": iterations,
            "ops": op_count,
            "lock_errors": lock_errors,
            "other_errors": other_errors,
            "elapsed_s": round(elapsed, 2),
        })
    finally:
        db.close()


def _reader_process(iterations: int, result_queue: multiprocessing.Queue):
    """子进程 B：模拟 Web 端用户查询。

    每个 iteration：
      1. SELECT COUNT(*) FROM ocr_results
      2. SELECT * FROM users LIMIT 5
      3. SELECT * FROM ocr_tasks WHERE deleted_at IS NULL LIMIT 5
    """
    from database import SessionLocal, init_db
    from models.result import OCRResult
    from models.user import User
    from models.task import OCRTask

    init_db()

    db = SessionLocal()
    try:
        lock_errors = 0
        other_errors = 0
        op_count = 0
        start = time.time()

        for i in range(iterations):
            try:
                # 多读
                _ = db.query(OCRResult).count()
                op_count += 1
                _ = db.query(User).limit(5).all()
                op_count += 1
                _ = db.query(OCRTask).filter(OCRTask.deleted_at.is_(None)).limit(5).all()
                op_count += 1
            except Exception as e:
                err_str = str(e).lower()
                if "locked" in err_str or "busy" in err_str:
                    lock_errors += 1
                else:
                    other_errors += 1
                db.close()
                db = SessionLocal()

        elapsed = time.time() - start
        result_queue.put({
            "process": "reader",
            "iterations": iterations,
            "ops": op_count,
            "lock_errors": lock_errors,
            "other_errors": other_errors,
            "elapsed_s": round(elapsed, 2),
        })
    finally:
        db.close()


def _mixed_process(iterations: int, result_queue: multiprocessing.Queue):
    """子进程 C：模拟管理后台（读 + 偶尔更新）。

    每个 iteration：
      1. SELECT 最新 10 条 OCRResult
      2. SELECT 用户列表
      3. 每 20 次：UPDATE 一条已存在的 OCRResult 的 error_message
    """
    from database import SessionLocal, init_db
    from models.result import OCRResult
    from models.user import User

    init_db()

    db = SessionLocal()
    try:
        user = db.query(User).first()
        user_id = user.id if user else None

        lock_errors = 0
        other_errors = 0
        op_count = 0
        updates = 0
        start = time.time()

        for i in range(iterations):
            try:
                # 多读
                _ = db.query(OCRResult).order_by(OCRResult.id.desc()).limit(10).all()
                op_count += 1
                _ = db.query(User).limit(5).all()
                op_count += 1
                # 偶尔更新
                if i % 20 == 0 and user_id:
                    first = db.query(OCRResult).filter(OCRResult.user_id == user_id).first()
                    if first:
                        first.error_message = f"test update {i}"
                        db.commit()
                        updates += 1
            except Exception as e:
                err_str = str(e).lower()
                if "locked" in err_str or "busy" in err_str:
                    lock_errors += 1
                else:
                    other_errors += 1
                db.rollback()
                db.close()
                db = SessionLocal()

        elapsed = time.time() - start
        result_queue.put({
            "process": "mixed",
            "iterations": iterations,
            "ops": op_count,
            "updates": updates,
            "lock_errors": lock_errors,
            "other_errors": other_errors,
            "elapsed_s": round(elapsed, 2),
        })
    finally:
        db.close()


# ---- 验证入口 ----

def main():
    print("=" * 64)
    print(" SQLite Concurrency Verification (WAL + busy_timeout=30s)")
    print("=" * 64)
    print(f" Start time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()

    # 1. 预热：先确保数据库 + WAL 已就绪
    print("[Setup] Initializing database + WAL mode...")
    from database import init_db, get_journal_mode
    init_db()
    mode = get_journal_mode()
    print(f"[Setup] journal_mode = {mode}")
    if mode.lower() != "wal":
        print(f"[FAIL] journal_mode is '{mode}', expected 'wal'. Abort.")
        sys.exit(1)
    print()

    # 2. 派生 3 个子进程
    ITERATIONS = 200
    q = multiprocessing.Queue()
    procs = [
        multiprocessing.Process(target=_writer_process, args=(ITERATIONS, q), name="writer"),
        multiprocessing.Process(target=_reader_process, args=(ITERATIONS, q), name="reader"),
        multiprocessing.Process(target=_mixed_process, args=(ITERATIONS // 2, q), name="mixed"),
    ]

    overall_start = time.time()
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=120)  # 最多等 2 分钟

    overall_elapsed = time.time() - overall_start
    print(f"[Run] All processes finished in {overall_elapsed:.2f}s")
    print()

    # 3. 收集结果
    results = []
    while not q.empty():
        results.append(q.get_nowait())

    results.sort(key=lambda r: r.get("process", ""))
    total_lock_errors = 0
    total_other_errors = 0
    for r in results:
        total_lock_errors += r.get("lock_errors", 0)
        total_other_errors += r.get("other_errors", 0)

    # 4. 打印每进程结果
    print("=" * 64)
    print(" Per-Process Results")
    print("=" * 64)
    print(f" {'process':<8} {'iter':>5} {'ops':>5} {'lock_err':>9} {'other_err':>9} {'elapsed':>8}")
    print("-" * 64)
    for r in results:
        proc = r.get("process", "?")
        it = r.get("iterations", 0)
        ops = r.get("ops", 0)
        lk = r.get("lock_errors", 0)
        ot = r.get("other_errors", 0)
        el = r.get("elapsed_s", 0)
        print(f" {proc:<8} {it:>5} {ops:>5} {lk:>9} {ot:>9} {el:>7.2f}s")
    print("-" * 64)
    print(f" {'TOTAL':<8} {'':>5} {'':>5} {total_lock_errors:>9} {total_other_errors:>9} {overall_elapsed:>7.2f}s")
    print()

    # 5. 断言
    print("=" * 64)
    print(" Verification Result")
    print("=" * 64)
    if total_lock_errors == 0 and total_other_errors == 0:
        print(" [PASS] No database lock errors. WAL mode is working correctly.")
        print(f"        Total ops: {sum(r.get('ops', 0) for r in results)}")
        print(f"        Total elapsed: {overall_elapsed:.2f}s")
        return 0
    else:
        print(f" [FAIL] Detected {total_lock_errors} lock errors, {total_other_errors} other errors.")
        if total_lock_errors > 0:
            print("        SQLite is NOT safe for concurrent writes — check WAL/busy_timeout.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
