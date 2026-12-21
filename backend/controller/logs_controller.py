"""
暖守 · 历史报警日志路由
=======================
基于 SQLite 持久化的历史事件 CRUD。
"""

import random
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Query

from . import state as module_state


def register_routes(app):
    @app.get("/api/logs")
    async def get_logs(
        limit: int = 50,
        offset: int = 0,
        level: Optional[str] = None,
        is_read: Optional[bool] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
    ):
        """
        获取历史事件日志（分页 + 多条件过滤）。

        Query Params:
            limit:      返回条数上限（默认 50）
            offset:     偏移量（分页用）
            level:      按级别筛选: low / medium / high
            is_read:    按已读/未读筛选: 1/0
            start_time: 开始时间 (ISO格式)
            end_time:   结束时间 (ISO格式)
        """
        if level and level.lower() not in ("low", "medium", "high"):
            return {"status": "error", "message": f"无效的 level: {level}"}

        try:
            events = module_state.database.get_events(
                limit=limit,
                offset=offset,
                level=level.lower() if level else None,
                is_read=is_read,
                start_time=start_time,
                end_time=end_time,
            )
            total = module_state.database.count_events(
                level=level.lower() if level else None,
                is_read=is_read,
                start_time=start_time,
                end_time=end_time,
            )
            for evt in events:
                clip_name = evt.get("video_path", "")
                evt["video_url"] = f"/clips/{clip_name}" if clip_name else ""
            return {
                "status": "ok",
                "total": total,
                "limit": limit,
                "offset": offset,
                "events": events,
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @app.post("/api/logs/{event_id}/read")
    async def mark_log_read(event_id: int):
        """标记事件为已读"""
        ok = module_state.database.update_read(event_id, is_read=True)
        if not ok:
            return {"status": "error", "message": f"事件 {event_id} 不存在"}
        return {"status": "ok", "message": "已标记为已读"}

    @app.delete("/api/logs/{event_id}")
    async def delete_log(event_id: int):
        """删除指定事件"""
        ok = module_state.database.delete_event(event_id)
        if not ok:
            return {"status": "error", "message": f"事件 {event_id} 不存在"}
        return {"status": "ok", "message": "事件已删除"}

    @app.get("/api/logs/stats")
    async def get_logs_stats():
        """报警日志统计"""
        try:
            stats = module_state.database.stats()
            return {"status": "ok", "data": stats}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    @app.post("/api/logs/seed")
    async def seed_logs(count: int = 30):
        """
        生成测试报警日志数据，用于前端开发调试。

        Query Params:
            count: 生成条数（默认 30，最大 200）
        """
        count = max(1, min(200, count))

        levels = ["low", "medium", "high"]
        descriptions = [
            "姿态异常检测触发",
            "髋部速度超阈值",
            "身高变化率异常",
            "初筛得分较高，进入精判",
            "Qwen 精判确认跌倒",
            "Qwen 精判判定为误报",
            "可疑跌倒事件",
            "连续多帧姿态丢失",
            "站立基线已建立",
            "MediaPipe 检测超时",
            "音频异常检测触发",
        ]

        records = []
        now = datetime.now()
        for i in range(count):
            ts = (now - timedelta(
                hours=random.randint(0, 72),
                minutes=random.randint(0, 59),
                seconds=random.randint(0, 59),
            )).strftime("%Y-%m-%d %H:%M:%S")
            level = random.choices(levels, weights=[3, 5, 2])[0]
            confidence = round(random.uniform(0.3, 0.99), 4)
            description = random.choice(descriptions)
            video_path = ""
            if random.random() < 0.2:
                video_path = f"clip_{uuid.uuid4().hex[:8]}.mp4"
            records.append((level, confidence, description, video_path, ts))

        try:
            module_state.database.insert_many(records)
            return {
                "status": "ok",
                "message": f"已生成 {len(records)} 条测试数据",
                "inserted": len(records),
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}
