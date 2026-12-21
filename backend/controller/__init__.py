"""
暖守 · controller 路由控制层
============================
将 main.py 中的 HTTP / WebSocket 路由按领域拆分到独立模块，
每个模块通过 register_routes(app) 注册路由。
"""

from .clips_controller import register_routes as register_clips
from .system_controller import register_routes as register_system
from .capture_controller import register_routes as register_capture
from .config_controller import register_routes as register_config
from .analyze_controller import register_routes as register_analyze
from .logs_controller import register_routes as register_logs
from .events_controller import register_routes as register_events
from .ws_controller import register_routes as register_ws
from .talk_controller import register_routes as register_talk
from .lifespan_controller import register_routes as register_lifespan
from .hardware_controller import register_routes as register_hardware


def register_all_routes(app):
    """注册所有路由到 FastAPI 应用实例"""
    register_clips(app)
    register_system(app)
    register_capture(app)
    register_config(app)
    register_analyze(app)
    register_logs(app)
    register_events(app)
    register_ws(app)
    register_talk(app)
    register_lifespan(app)
    register_hardware(app)
