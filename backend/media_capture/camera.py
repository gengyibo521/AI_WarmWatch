"""
暖守 · 摄像头采集模块 (OpenCV)
============================
提供摄像头视频帧采集功能，支持分辨率/帧率配置。
"""

import cv2
import threading
import time
from typing import Optional, Callable
import numpy as np


class Camera:
    """OpenCV 摄像头采集器"""

    def __init__(self, camera_id: int = 0, width: int = 640, height: int = 480, fps: int = 30):
        self.camera_id = camera_id
        self.width = width
        self.height = height
        self.target_fps = fps
        self._cap: Optional[cv2.VideoCapture] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_frame: Optional[np.ndarray] = None
        self._frame_lock = threading.Lock()
        self._frame_count = 0
        self._fps_actual = 0.0
        self._callback: Optional[Callable[[np.ndarray], None]] = None

    # ── 生命周期 ──────────────────────────────────────────────

    def open(self) -> bool:
        """打开摄像头"""
        self._cap = cv2.VideoCapture(self.camera_id, cv2.CAP_DSHOW)
        if not self._cap.isOpened():
            return False
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self._cap.set(cv2.CAP_PROP_FPS, self.target_fps)
        # 读取实际参数
        self.width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self._fps_actual = self._cap.get(cv2.CAP_PROP_FPS)
        return True

    def start(self, callback: Optional[Callable[[np.ndarray], None]] = None):
        """启动采集线程"""
        if self._running:
            return
        if self._cap is None or not self._cap.isOpened():
            if not self.open():
                raise RuntimeError("无法打开摄像头")
        self._running = True
        self._callback = callback
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()

    def stop(self):
        """停止采集线程"""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None
        self._release()

    def _release(self):
        if self._cap:
            try:
                self._cap.release()
            except Exception as e:
                print(f"[WARN] 摄像头释放异常（可忽略）: {e}")
            self._cap = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()

    # ── 内部循环 ──────────────────────────────────────────────

    def _capture_loop(self):
        """后台采集循环"""
        while self._running:
            ret, frame = self._cap.read()
            if not ret:
                time.sleep(0.01)
                continue
            with self._frame_lock:
                self._last_frame = frame
            self._frame_count += 1
            if self._callback:
                self._callback(frame)
            # 帧率控制（粗略）
            time.sleep(1.0 / self.target_fps)

    # ── 读取帧 ────────────────────────────────────────────────

    def read(self) -> Optional[np.ndarray]:
        """读取最新一帧（非阻塞）"""
        with self._frame_lock:
            if self._last_frame is None:
                return None
            return self._last_frame.copy()

    def read_blocking(self, timeout: float = 5.0) -> Optional[np.ndarray]:
        """阻塞读取一帧（用于单次拍照模式）"""
        if self._cap is None:
            return None
        start = time.time()
        while time.time() - start < timeout:
            ret, frame = self._cap.read()
            if ret:
                return frame
            time.sleep(0.03)
        return None

    # ── 属性 ──────────────────────────────────────────────────

    @property
    def is_opened(self) -> bool:
        return self._cap is not None and self._cap.isOpened()

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def fps(self) -> float:
        return self._fps_actual if self._fps_actual > 0 else self.target_fps

    @property
    def frame_count(self) -> int:
        return self._frame_count

    # ── 静态工具 ──────────────────────────────────────────────

    @staticmethod
    def list_cameras(max_tested: int = 5) -> list[int]:
        """列举可用的摄像头索引"""
        available = []
        for i in range(max_tested):
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if cap.isOpened():
                available.append(i)
            cap.release()
        return available
