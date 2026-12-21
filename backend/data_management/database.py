"""
暖守 · SQLite 事件持久化存储
============================
提供事件的创建、查询、更新、分页、统计功能。

数据库表设计:
    CREATE TABLE events (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp   DATETIME DEFAULT CURRENT_TIMESTAMP,
        level       TEXT CHECK(level IN ('low','medium','high')),
        confidence  REAL,
        description TEXT,
        video_path  TEXT,
        is_read     BOOLEAN DEFAULT 0
    );

Usage:
    from database import Database
    db = Database()
    db.insert_event("medium", 0.85, "检测到跌倒", "/clips/xxx.mp4")
    events = db.get_events(limit=20)
    db.update_read(event_id=3)
"""

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from typing import Generator, Optional

# ── 默认数据库路径 ──────────────────────────────────────────────────
_DEFAULT_DB_DIR = os.path.join(os.path.dirname(__file__), "data")
_DEFAULT_DB_PATH = os.path.join(_DEFAULT_DB_DIR, "warmwatch.db")

# ── 建表 DDL ────────────────────────────────────────────────────────
_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp   DATETIME DEFAULT (datetime('now', 'localtime')),
    level       TEXT CHECK(level IN ('low','medium','high')),
    confidence  REAL,
    description TEXT,
    video_path  TEXT,
    audio_text  TEXT DEFAULT '无',
    is_read     BOOLEAN DEFAULT 0
);
"""

# ── 检测配置表（阶段六） ────────────────────────────────────────────
_CREATE_DETECT_CONFIG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS config (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# ── 报警配置表 ──────────────────────────────────────────────────────
_CREATE_ALERT_CONFIG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS alert_config (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# ── 索引 ────────────────────────────────────────────────────────────
_CREATE_INDEX_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_events_level ON events(level);",
    "CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);",
    "CREATE INDEX IF NOT EXISTS idx_events_is_read ON events(is_read);",
]

# ── 旧表迁移：为已有数据库添加 audio_text 列（幂等） ────────────────
_MIGRATE_ADD_AUDIO_TEXT_SQL = (
    "ALTER TABLE events ADD COLUMN audio_text TEXT DEFAULT '无';"
)

# ── 默认报警配置 ────────────────────────────────────────────────────
_DEFAULT_ALERT_CONFIG = {
    "dingtalk_webhook": "",
    "wechat_webhook": "",
    "alert_phone": "",
    "sms_api_key": "",
}


class Database:
    """
    SQLite 事件持久化管理器，线程安全（每次操作独立连接）。

    Args:
        db_path: SQLite 数据库文件路径
        auto_create: 是否自动创建表（默认 True）
    """

    def __init__(self, db_path: str = _DEFAULT_DB_PATH, auto_create: bool = True):
        self.db_path = db_path
        # 确保目录存在
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        if auto_create:
            self._init_db()

    # ── 连接管理 ────────────────────────────────────────────────

    @contextmanager
    def _get_conn(self) -> Generator[sqlite3.Connection, None, None]:
        """
        获取数据库连接（上下文管理器，自动提交/回滚）。

        Yields:
            sqlite3.Connection
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        """初始化数据库表与索引（幂等）"""
        with self._get_conn() as conn:
            conn.execute(_CREATE_TABLE_SQL)
            conn.execute(_CREATE_DETECT_CONFIG_TABLE_SQL)
            conn.execute(_CREATE_ALERT_CONFIG_TABLE_SQL)
            for idx_sql in _CREATE_INDEX_SQL:
                conn.execute(idx_sql)
            # 迁移：为旧表添加 audio_text 列（若已存在则忽略错误）
            try:
                conn.execute(_MIGRATE_ADD_AUDIO_TEXT_SQL)
            except Exception:
                pass
            # 插入默认检测配置（如键不存在）
            _default_detect = {
                "hip_speed_threshold": "2.5",
                "height_drop_threshold": "0.6",
                "trigger_score": "0.5",
                "api_key": "",
            }
            for key, value in _default_detect.items():
                conn.execute(
                    "INSERT OR IGNORE INTO config (key, value) VALUES (?, ?)",
                    (key, value),
                )
            # 插入默认报警配置（如键不存在）
            for key, value in _DEFAULT_ALERT_CONFIG.items():
                conn.execute(
                    "INSERT OR IGNORE INTO alert_config (key, value) VALUES (?, ?)",
                    (key, value),
                )

    # ── 任务4: 事件 CRUD ───────────────────────────────────────

    # ── C: 插入单条事件 ────────────────────────────────────────

    def insert_event(
        self,
        level: str,
        confidence: float,
        description: str = "",
        video_path: str = "",
        audio_text: str = "无",
        timestamp: Optional[str] = None,
    ) -> int:
        """
        插入一条事件记录。

        Args:
            level:       事件级别 "low" | "medium" | "high"
            confidence:  置信度 [0, 1]
            description: 描述文本
            video_path:  关联视频路径
            audio_text:  音频语音识别文字，默认为 "无"
            timestamp:   可选，ISO 格式时间字符串，默认使用数据库 CURRENT_TIMESTAMP

        Returns:
            int: 新插入记录的自增 ID
        """
        level = level.lower()
        if level not in ("low", "medium", "high"):
            raise ValueError(f"无效的事件级别: {level}")

        confidence = max(0.0, min(1.0, float(confidence)))

        with self._get_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO events (level, confidence, description, video_path, audio_text, timestamp)
                VALUES (?, ?, ?, ?, ?, COALESCE(?, datetime('now', 'localtime')))
                """,
                (level, confidence, description, video_path, audio_text, timestamp),
            )
            return cur.lastrowid  # type: ignore

    # ── R: 条件查询 ────────────────────────────────────────────

    def get_events(
        self,
        limit: int = 50,
        offset: int = 0,
        level: Optional[str] = None,
        is_read: Optional[bool] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        order_desc: bool = True,
    ) -> list[dict]:
        """
        查询事件记录（支持多条件过滤与分页）。

        Args:
            limit:      返回条数上限
            offset:     偏移量（用于分页）
            level:      按级别筛选，如 "low" | "medium" | "high"
            is_read:    按已读/未读筛选
            start_time: 开始时间（ISO格式），如 "2025-01-01 00:00:00"
            end_time:   结束时间（ISO格式）
            order_desc: 是否按时间倒序（最新在前）

        Returns:
            list[dict]: 事件字典列表
        """
        conditions: list[str] = []
        params: list = []

        if level:
            conditions.append("level = ?")
            params.append(level)

        if is_read is not None:
            conditions.append("is_read = ?")
            params.append(1 if is_read else 0)

        if start_time:
            conditions.append("timestamp >= ?")
            params.append(start_time)

        if end_time:
            conditions.append("timestamp <= ?")
            params.append(end_time)

        where = ""
        if conditions:
            where = "WHERE " + " AND ".join(conditions)

        order = "DESC" if order_desc else "ASC"

        sql = (
            f"SELECT id, timestamp, level, confidence, "
            f"       description, video_path, audio_text, is_read "
            f"FROM events {where} ORDER BY id {order} LIMIT ? OFFSET ?"
        )
        params.extend([limit, offset])

        with self._get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(row) for row in rows]

    # ── R: 按 ID 查询单条 ─────────────────────────────────────

    def get_event_by_id(self, event_id: int) -> Optional[dict]:
        """
        根据 ID 查询单条事件。

        Args:
            event_id: 事件 ID

        Returns:
            Optional[dict]: 事件字典，不存在返回 None
        """
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT id, timestamp, level, confidence, "
                "       description, video_path, audio_text, is_read "
                "FROM events WHERE id = ?",
                (event_id,),
            ).fetchone()
            return dict(row) if row else None

    # ── U: 更新已读状态 ───────────────────────────────────────

    def update_read(self, event_id: int, is_read: bool = True) -> bool:
        """
        更新事件的已读状态。

        Args:
            event_id: 事件 ID
            is_read:  是否已读

        Returns:
            bool: 更新成功返回 True，事件不存在返回 False
        """
        with self._get_conn() as conn:
            cur = conn.execute(
                "UPDATE events SET is_read = ? WHERE id = ?",
                (1 if is_read else 0, event_id),
            )
            return cur.rowcount > 0

    # ── D: 删除事件 ───────────────────────────────────────────

    def delete_event(self, event_id: int) -> bool:
        """
        删除指定事件。

        Args:
            event_id: 事件 ID

        Returns:
            bool: 删除成功返回 True，事件不存在返回 False
        """
        with self._get_conn() as conn:
            cur = conn.execute(
                "DELETE FROM events WHERE id = ?",
                (event_id,),
            )
            return cur.rowcount > 0

    # ── 统计 ──────────────────────────────────────────────────

    def count_events(
        self,
        level: Optional[str] = None,
        is_read: Optional[bool] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
    ) -> int:
        """
        统计符合条件的事件总数（用于分页计算）。

        Args:
            level:      按级别筛选
            is_read:    按已读/未读筛选
            start_time: 开始时间
            end_time:   结束时间

        Returns:
            int: 事件总数
        """
        conditions: list[str] = []
        params: list = []

        if level:
            conditions.append("level = ?")
            params.append(level)

        if is_read is not None:
            conditions.append("is_read = ?")
            params.append(1 if is_read else 0)

        if start_time:
            conditions.append("timestamp >= ?")
            params.append(start_time)

        if end_time:
            conditions.append("timestamp <= ?")
            params.append(end_time)

        where = ""
        if conditions:
            where = "WHERE " + " AND ".join(conditions)

        with self._get_conn() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) as cnt FROM events {where}", params
            ).fetchone()
            return row["cnt"] if row else 0

    def stats(self) -> dict:
        """
        数据库整体统计。

        Returns:
            dict:
                total:     总条数
                low:       低级事件数
                medium:    中级事件数
                high:      高级事件数
                unread:    未读事件数
                latest_id: 最新事件 ID
        """
        with self._get_conn() as conn:
            total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            low = conn.execute(
                "SELECT COUNT(*) FROM events WHERE level='low'"
            ).fetchone()[0]
            medium = conn.execute(
                "SELECT COUNT(*) FROM events WHERE level='medium'"
            ).fetchone()[0]
            high = conn.execute(
                "SELECT COUNT(*) FROM events WHERE level='high'"
            ).fetchone()[0]
            unread = conn.execute(
                "SELECT COUNT(*) FROM events WHERE is_read=0"
            ).fetchone()[0]
            latest = conn.execute(
                "SELECT MAX(id) FROM events"
            ).fetchone()[0]

        return {
            "total": total,
            "low": low,
            "medium": medium,
            "high": high,
            "unread": unread,
            "latest_id": latest or 0,
        }

    # ── 批量插入（用于测试或迁移） ─────────────────────────────

    def insert_many(
        self, records: list[tuple]
    ) -> int:
        """
        批量插入事件。

        Args:
            records: [(level, confidence, description, video_path), ...]
                     可选第五项为 timestamp (ISO格式字符串)

        Returns:
            int: 插入条数
        """
        validated = []
        for rec in records:
            level = rec[0].lower() if rec[0] else "low"
            if level not in ("low", "medium", "high"):
                level = "low"
            confidence = max(0.0, min(1.0, float(rec[1] if len(rec) > 1 else 0.0)))
            description = rec[2] if len(rec) > 2 else ""
            video_path = rec[3] if len(rec) > 3 else ""
            timestamp = rec[4] if len(rec) > 4 else None
            validated.append((level, confidence, description, video_path, timestamp))

        with self._get_conn() as conn:
            conn.executemany(
                """
                INSERT INTO events (level, confidence, description, video_path, timestamp)
                VALUES (?, ?, ?, ?, COALESCE(?, datetime('now', 'localtime')))
                """,
                validated,
            )
    # ════════════════════════════════════════════════════════════════
    #  检测配置 CRUD（阶段六: 持久化检测参数）
    # ════════════════════════════════════════════════════════════════
    
        def get_config(self) -> dict:
            """
            获取检测配置（从 config 表读取键值对）。
    
            Returns:
                dict: {"hip_speed_threshold": 2.5, "height_drop_threshold": 0.6, "trigger_score": 0.5,
                       "api_key": "", ...}
            """
            defaults = {
                "hip_speed_threshold": 2.5,
                "height_drop_threshold": 0.6,
                "trigger_score": 0.5,
                "api_key": "",
            }
            try:
                with self._get_conn() as conn:
                    rows = conn.execute(
                        "SELECT key, value FROM config"
                    ).fetchall()
                    stored = {row["key"]: row["value"] for row in rows}
                    # 类型转换: 数值字段转 float
                    for key in ("hip_speed_threshold", "height_drop_threshold", "trigger_score"):
                        if key in stored:
                            try:
                                stored[key] = float(stored[key])
                            except (ValueError, TypeError):
                                stored[key] = defaults.get(key, 0)
                    result = dict(defaults)
                    result.update(stored)
                    return result
            except Exception:
                return dict(defaults)
    
        def save_config(self, config: dict) -> bool:
            """
            保存检测配置到 config 表（UPSERT）。
    
            Args:
                config: {"hip_speed_threshold": 2.5, "height_drop_threshold": 0.6, ...}
    
            Returns:
                bool: True
            """
            allowed_keys = {
                "hip_speed_threshold", "height_drop_threshold",
                "trigger_score", "api_key",
            }
            with self._get_conn() as conn:
                for key, value in config.items():
                    if key not in allowed_keys:
                        continue
                    conn.execute(
                        "INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)",
                        (key, str(value)),
                    )
            return True
    
        # ════════════════════════════════════════════════════════════════
        #  报警配置 CRUD
        # ════════════════════════════════════════════════════════════════

    def get_alert_config(self) -> dict:
        """
        获取所有报警配置（键值对形式）。

        Returns:
            dict: {"dingtalk_webhook": "...", "wechat_webhook": "...", ...}
        """
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT key, value FROM alert_config"
            ).fetchall()
            return {row["key"]: row["value"] for row in rows}

    def save_alert_config(self, config: dict) -> bool:
        """
        保存报警配置（UPSERT，只更新已知键，忽略未知键）。

        Args:
            config: {"dingtalk_webhook": "...", "wechat_webhook": "...", ...}

        Returns:
            bool: True
        """
        allowed_keys = set(_DEFAULT_ALERT_CONFIG.keys())
        with self._get_conn() as conn:
            for key, value in config.items():
                if key not in allowed_keys:
                    continue
                conn.execute(
                    "INSERT OR REPLACE INTO alert_config (key, value) VALUES (?, ?)",
                    (key, str(value)),
                )
        return True


# ══════════════════════════════════════════════════════════════════════
#  独立测试
# ══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    print(f"=== Database 自测试 (db: {db_path}) ===")
    db = Database(db_path)

    # 插入
    id1 = db.insert_event("low", 0.3, "轻微异常", "")
    id2 = db.insert_event("medium", 0.75, "可疑跌倒", "/clips/001.mp4")
    id3 = db.insert_event("high", 0.95, "确认跌倒!", "/clips/002.mp4")
    print(f"插入 3 条: id={id1}, {id2}, {id3}")

    # 按 ID 查询
    ev = db.get_event_by_id(id2)
    print(f"查询 id={id2}: {ev}")

    # 多条件查询
    events = db.get_events(level="high")
    print(f"高级别事件: {len(events)} 条")

    # 分页
    page = db.get_events(limit=2, offset=0)
    print(f"分页 [0:2]: {len(page)} 条")

    # 更新已读
    ok = db.update_read(id1, is_read=True)
    print(f"标记已读 id={id1}: {ok}")

    # 删除
    ok = db.delete_event(id3)
    print(f"删除 id={id3}: {ok}")

    # 统计
    stats = db.stats()
    print(f"统计: {stats}")

    # 清理
    os.unlink(db_path)
    print("=== 自测试通过 ===")
