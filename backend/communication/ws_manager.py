"""
暖守 · WebSocket 实时通信管理器
=============================
管理 /ws/realtime 连接的生命周期，负责视频帧推送、状态广播、报警推送。
"""

import asyncio
import base64
import time
from typing import Optional

import cv2
import numpy as np
from fastapi import WebSocket


class WSManager:
    """WebSocket 连接管理器，支持帧推送、状态广播、报警推送"""

    def __init__(self):
        self.active_connections: list[WebSocket] = []
        self._frame_queue: asyncio.Queue = asyncio.Queue(maxsize=2)

    # ── 连接生命周期 ──────────────────────────────────────────

    async def connect(self, ws: WebSocket):
        """接受新 WebSocket 连接"""
        await ws.accept()
        self.active_connections.append(ws)
        print(f"[WS] 新客户端连接，当前连接数: {len(self.active_connections)}")

    def disconnect(self, ws: WebSocket):
        """断开 WebSocket 连接"""
        if ws in self.active_connections:
            self.active_connections.remove(ws)
            print(f"[WS] 客户端断开，当前连接数: {len(self.active_connections)}")

    # ── 广播 ──────────────────────────────────────────────────

    async def broadcast(self, message: dict):
        """广播 JSON 消息给所有连接的客户端"""
        for conn in self.active_connections.copy():
            try:
                await conn.send_json(message)
            except Exception:
                self.disconnect(conn)

    # ── 视频帧推送 ────────────────────────────────────────────

    async def push_frame(
        self,
        frame: np.ndarray,
        timestamp: Optional[float] = None,
        landmarks: Optional[list[dict]] = None,
    ):
        """
        将 OpenCV 帧编码为 JPEG base64 并推送给所有客户端，可选包含姿态关键点。

        Args:
            frame: BGR 图像 (H, W, 3)
            timestamp: 时间戳，默认使用 time.time()
            landmarks: 姿态关键点列表 [{x, y, visibility}...]，默认 None
        """
        if not self.active_connections:
            return
        if timestamp is None:
            timestamp = time.time()

        try:
            # JPEG 编码，质量 70 可平衡带宽与清晰度
            _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            b64 = base64.b64encode(jpeg.tobytes()).decode("utf-8")
            msg: dict = {
                "type": "frame",
                "data": b64,
                "timestamp": timestamp,
            }
            if landmarks is not None:
                msg["landmarks"] = landmarks
            await self.broadcast(msg)
        except Exception as e:
            print(f"[WS] 帧推送失败: {e}")

    # ── 状态推送 ──────────────────────────────────────────────

    async def push_status(
        self,
        state: str,
        confidence: float,
        timestamp: Optional[float] = None,
    ):
        """
        推送系统检测状态。

        Args:
            state: 检测状态 (normal / suspicious / fallen)
            confidence: 置信度 [0, 1]
        """
        if not self.active_connections:
            return
        if timestamp is None:
            timestamp = time.time()

        await self.broadcast({
            "type": "status",
            "state": state,
            "confidence": round(float(confidence), 4),
            "timestamp": timestamp,
        })

    # ── 报警推送 ──────────────────────────────────────────────

    async def push_alert(
        self,
        level: str,
        message: str,
        timestamp: Optional[float] = None,
    ):
        """
        推送报警消息。

        Args:
            level: 报警级别 (low / medium / high)
            message: 报警描述
        """
        if not self.active_connections:
            return
        if timestamp is None:
            timestamp = time.time()

        await self.broadcast({
            "type": "alert",
            "level": level,
            "message": message,
            "timestamp": timestamp,
        })

    # ── Qwen 精判结果推送 ────────────────────────────────────

    async def push_judgement(
        self,
        is_fall: bool,
        confidence: float,
        urgency: str,
        description: str,
        elapsed_sec: float,
        event_id: str = "",
        timestamp: Optional[float] = None,
        audio_text: str = "无",
    ):
        """
        推送 Qwen 多模态精判结果。

        Args:
            is_fall: 是否真的跌倒
            confidence: 置信度 [0, 1]
            urgency: 紧急等级
            description: 文本描述
            elapsed_sec: API 调用耗时
            event_id: 事件 ID
            timestamp: 触发时间戳
            audio_text: 音频语音识别文字，默认为 "无"
        """
        if not self.active_connections:
            return
        if timestamp is None:
            timestamp = time.time()

        await self.broadcast({
            "type": "judgement",
            "is_fall": is_fall,
            "confidence": round(float(confidence), 4),
            "urgency": urgency,
            "description": description,
            "audio_text": audio_text,
            "elapsed_sec": round(elapsed_sec, 2),
            "event_id": event_id,
            "timestamp": timestamp,
        })

    # ── 属性 ──────────────────────────────────────────────────

    @property
    def count(self) -> int:
        """当前连接数"""
        return len(self.active_connections)
