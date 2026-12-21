"""
暖守 · 实时对话 WebSocket
=======================
接收前端/硬件音频并转发（硬件模式）或回环（PC 模拟模式）。
"""
import json
import uuid
from fastapi import WebSocket, WebSocketDisconnect


class _TalkManager:
    def __init__(self):
        self._conns: dict[str, WebSocket] = {}

    async def handle(self, ws: WebSocket):
        await ws.accept()
        cid = uuid.uuid4().hex[:8]
        self._conns[cid] = ws
        try:
            while True:
                data = await ws.receive()
                if "text" in data:
                    msg = json.loads(data["text"])
                    if msg.get("type") == "ping":
                        await ws.send_json({"type": "pong"})
                elif "bytes" in data:
                    # PC 模拟：原样回环，用户听到自己声音
                    await ws.send_bytes(data["bytes"])
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            self._conns.pop(cid, None)


_talk = _TalkManager()


def register_routes(app):
    @app.websocket("/ws/talk")
    async def talk_endpoint(ws: WebSocket):
        await _talk.handle(ws)
