"""
暖守 · 硬件设备状态管理
=======================
跟踪行空板等硬件设备的连接状态、心跳、硬件信息。
"""

import time
import threading
from typing import Optional


class HardwareState:
    """硬件设备状态管理类"""

    def __init__(self):
        self._lock = threading.Lock()

        # 连接状态
        self.connected = False
        self.connection_id: Optional[str] = None
        self.connected_at: float = 0.0
        self.last_heartbeat: float = 0.0

        # 硬件信息
        self.hardware_info: dict = {}

        # 摄像头/麦克风状态
        self.camera_online = False
        self.mic_online = False

        # 帧统计
        self.frames_received: int = 0
        self.last_frame_time: float = 0.0
        self.fps: float = 0.0
        self._fps_counter: int = 0
        self._fps_start_time: float = 0.0

        # 心跳超时配置
        self.heartbeat_timeout: float = 10.0  # 秒

    def on_connect(self, connection_id: str, hardware_info: dict = None):
        """硬件连接建立"""
        with self._lock:
            self.connected = True
            self.connection_id = connection_id
            self.connected_at = time.time()
            self.last_heartbeat = time.time()
            self.hardware_info = hardware_info or {}
            self.camera_online = True
            self.mic_online = True
            self.frames_received = 0
            self._fps_counter = 0
            self._fps_start_time = time.time()
            print(f"[硬件] 设备已连接: {connection_id}")

    def on_disconnect(self):
        """硬件断开连接"""
        with self._lock:
            self.connected = False
            self.connection_id = None
            self.camera_online = False
            self.mic_online = False
            print("[硬件] 设备已断开")

    def on_heartbeat(self, info: dict = None):
        """收到心跳"""
        with self._lock:
            self.last_heartbeat = time.time()
            if info:
                self.hardware_info.update(info)

    def on_frame_received(self):
        """收到一帧"""
        with self._lock:
            self.frames_received += 1
            self.last_frame_time = time.time()
            self._fps_counter += 1

            # 计算 FPS
            now = time.time()
            if self._fps_start_time == 0:
                self._fps_start_time = now
            elapsed = now - self._fps_start_time
            if elapsed >= 1.0:
                self.fps = self._fps_counter / elapsed
                self._fps_counter = 0
                self._fps_start_time = now

    def is_heartbeat_timeout(self) -> bool:
        """检查心跳是否超时"""
        if not self.connected:
            return False
        return (time.time() - self.last_heartbeat) > self.heartbeat_timeout

    def get_status(self) -> dict:
        """获取硬件状态摘要"""
        with self._lock:
            return {
                "connected": self.connected,
                "connection_id": self.connection_id,
                "connected_at": self.connected_at,
                "last_heartbeat": self.last_heartbeat,
                "camera_online": self.camera_online,
                "mic_online": self.mic_online,
                "frames_received": self.frames_received,
                "fps": round(self.fps, 1),
                "hardware_info": self.hardware_info,
            }

    def to_dict(self) -> dict:
        """转换为字典（用于系统状态）"""
        return self.get_status()
