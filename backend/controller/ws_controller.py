"""
暖守 · WebSocket 端点路由
=========================
实时视频帧推送、状态推送、精判结果推送。
"""

import json
import time

from fastapi import WebSocket, WebSocketDisconnect

from . import state as module_state


def register_routes(app):
    @app.websocket("/ws/realtime")
    async def websocket_endpoint(ws: WebSocket):
        await module_state.ws_manager.connect(ws)
        try:
            while True:
                data = await ws.receive_text()
                msg = json.loads(data) if isinstance(data, str) else data
                action = msg.get("action", "")

                if action == "ping":
                    await ws.send_json({
                        "type": "pong",
                        "timestamp": time.time(),
                    })

                elif action == "get_status":
                    status = module_state.get_system_status()
                    await ws.send_json({
                        "type": "status",
                        "state": module_state.get_detection_state(),
                        "confidence": module_state._system_status.get("confidence", 0.0),
                        **status,
                        "timestamp": time.time(),
                    })

                elif action == "get_frame":
                    if module_state.camera and module_state.camera.is_running:
                        frame = module_state.camera.read()
                        if frame is not None:
                            import cv2
                            import base64
                            _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                            b64 = base64.b64encode(jpeg.tobytes()).decode("utf-8")
                            await ws.send_json({
                                "type": "frame",
                                "data": b64,
                                "timestamp": time.time(),
                                "landmarks": module_state._latest_landmarks,
                            })
                else:
                    await ws.send_json({
                        "type": "error",
                        "message": f"未知 action: {action}",
                    })

        except WebSocketDisconnect:
            module_state.ws_manager.disconnect(ws)
        except Exception as e:
            print(f"[WS ERROR] {e}")
            module_state.ws_manager.disconnect(ws)
