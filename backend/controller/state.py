"""
暖守 · 全局状态与共享模块实例
=============================
所有 controller 模块通过 from .state import ... 获取共享的
全局变量、模块实例和内部函数，避免循环导入。
"""

import os
import threading
import time
import asyncio
from typing import Optional

import psutil

from media_capture.camera import Camera
from media_capture.audio import AudioCapture
from pose_fall_detection.pose_detector import PoseDetector
from pose_fall_detection.fall_detector import FallDetector
from streaming.buffer import RingBuffer
from communication.ws_manager import WSManager
from ai_judgment.qwen_client import QwenClient
from ai_judgment.event_manager import EventManager
from event_alerting.alerter import Alerter
from data_management.database import Database

# ===== 服务器启动时间（用于计算运行时长） =====
import time as _time_module
SERVER_START_TIME: float = _time_module.time()

# ===== 目录路径 =====
_CLIPS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "clips")
os.makedirs(_CLIPS_DIR, exist_ok=True)

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# ===== 系统状态 =====
_system_status = {
    "camera": False,
    "running": True,
    "cpu": 0.0,
    "memory": 0.0,
    "detection": "idle",       # idle / monitoring / suspicious / fallen
    "confidence": 0.0,
}

# ===== 模块实例 =====
camera: Optional[Camera] = None
audio: Optional[AudioCapture] = None
pose_detector: Optional[PoseDetector] = None
fall_detector: Optional[FallDetector] = None
buffer: Optional[RingBuffer] = None
qwen_client: Optional[QwenClient] = None
event_manager: EventManager = EventManager(
    cooldown_sec=30.0,
    max_events=100,
    event_window=10.0,
)
database = Database()

# 从数据库加载报警配置
_alert_cfg = database.get_alert_config()
alerter = Alerter(
    dingtalk_webhook=_alert_cfg.get("dingtalk_webhook", ""),
    wechat_webhook=_alert_cfg.get("wechat_webhook", ""),
    phone_number=_alert_cfg.get("alert_phone", ""),
    sms_api_key=_alert_cfg.get("sms_api_key", ""),
)

# ===== 设备配置 =====
device_config = {
    "source": "pc",          # "pc" | "hardware"
    "camera_id": 0,
    "audio_device_index": None,
}

# ===== 采集与控制 =====
_capture_thread: Optional[threading.Thread] = None
_capture_running = False

# ===== 最新姿态关键点 =====
_latest_landmarks: Optional[list[dict]] = None

# ===== 硬件设备帧缓冲区 =====
_hardware_latest_frame = None  # 存储硬件端最新帧，供前端推送

# ===== 阶段四: 扩展状态跟踪 =====
_extension_start_time: float = 0.0
_extension_active: bool = False
_judge_thread: Optional[threading.Thread] = None

# ===== 状态映射 =====
_DETECTION_TO_STATE = {
    "idle": "normal",
    "monitoring": "normal",
    "suspicious": "suspicious",
    "fallen": "fallen",
}

# ===== WebSocket 管理器 =====
ws_manager = WSManager()
_frame_push_task: Optional[asyncio.Task] = None


def get_system_status():
    """获取系统状态（含最新 CPU/内存）"""
    _system_status["cpu"] = round(psutil.cpu_percent(interval=0), 1)
    _system_status["memory"] = round(psutil.virtual_memory().percent, 1)
    return _system_status


def get_detection_state():
    """获取前端友好状态"""
    return _DETECTION_TO_STATE.get(
        _system_status.get("detection", "idle"), "normal"
    )
