"""
暖守 · 系统状态路由
===================
健康检查、系统状态查询、运行时长。
"""

import time

from fastapi.responses import JSONResponse

from .state import get_system_status, SERVER_START_TIME


def register_routes(app):
    @app.get("/")
    async def health_check():
        return {"status": "ok", "service": "暖守跌倒监测系统", "version": "4.0.0"}

    @app.get("/api/status")
    async def get_status():
        status = get_system_status()
        return {"status": "ok", "data": {**status}}

    @app.get("/api/system/uptime")
    async def get_uptime():
        """获取系统运行时长"""
        uptime_seconds = int(time.time() - SERVER_START_TIME)
        return {
            "status": "ok",
            "uptime_seconds": uptime_seconds,
            "start_time": SERVER_START_TIME,
        }
