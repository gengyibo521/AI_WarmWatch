"""
暖守 · 视频文件服务路由
=======================
提供 /clips/{filename} 视频文件访问。
"""

import os

from fastapi.responses import FileResponse

from .state import _CLIPS_DIR


def register_routes(app):
    @app.get("/clips/{filename:path}")
    async def serve_clip(filename: str):
        """通过主应用路由提供视频文件访问，确保 CORS 中间件、鉴权等覆盖"""
        file_path = os.path.join(_CLIPS_DIR, filename)
        # 防止路径穿越
        real_path = os.path.realpath(file_path)
        if not real_path.startswith(os.path.realpath(_CLIPS_DIR)):
            return {"status": "error", "message": "Forbidden"}
        if not os.path.exists(real_path) or not os.path.isfile(real_path):
            return {"status": "error", "message": "File not found"}
        return FileResponse(
            real_path,
            media_type="video/mp4",
            headers={
                "Accept-Ranges": "bytes",
                "Cache-Control": "public, max-age=3600",
            },
        )
