"""
暖守 · Qwen 精判事件路由
=========================
精判事件列表查询、确认处理、Qwen 状态查询。
"""

from . import state as module_state


def register_routes(app):
    @app.get("/api/events")
    async def get_events(limit: int = 10):
        """获取最近精判事件列表"""
        recent = module_state.event_manager.get_recent_events(limit=limit)
        return {
            "status": "ok",
            "total": module_state.event_manager.total_events,
            "events": [e.to_dict() for e in recent],
        }

    @app.get("/api/events/latest")
    async def get_latest_event():
        """获取最新精判事件"""
        event = module_state.event_manager.get_latest_event()
        if event is None:
            return {"status": "ok", "event": None}
        return {"status": "ok", "event": event.to_dict()}

    @app.post("/api/events/{event_id}/acknowledge")
    async def acknowledge_event(event_id: str):
        """确认事件（标记已处理）"""
        ok = module_state.event_manager.acknowledge_event(event_id)
        if not ok:
            return {"status": "error", "message": f"事件 {event_id} 不存在"}
        return {"status": "ok", "message": "事件已确认"}

    @app.get("/api/qwen/status")
    async def get_qwen_status():
        """获取 Qwen 精判模块状态"""
        return {
            "status": "ok",
            "configured": module_state.qwen_client is not None,
            "model": module_state.qwen_client.model if module_state.qwen_client else None,
            "events": module_state.event_manager.stats(),
        }
