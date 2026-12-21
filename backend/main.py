"""
暖守 · FastAPI 主服务入口（阶段四集成）
======================================
集成音视频采集、MediaPipe 姿态检测、跌倒初筛、环形缓存、WebSocket实时画面推送、
Qwen 大模型精判回调。

所有路由已按领域拆分到 controller/ 目录，此处仅创建应用实例并注册路由。
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from controller import register_all_routes

app = FastAPI(title="暖守跌倒监测系统", version="4.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册所有路由（HTTP / WebSocket / 生命周期事件）
register_all_routes(app)
