"""
暖守 · 硬件设备 WebSocket 端点
==============================
处理行空板等硬件设备的连接、视频帧接收、心跳、语音播报指令下发。
"""

import json
import time
import uuid
import struct
import asyncio

import cv2
import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from . import state as module_state
from .hardware_state import HardwareState


router = APIRouter()

# 硬件状态实例
hardware_state = HardwareState()


def register_routes(app):
    """注册硬件相关路由"""

    @app.get("/api/hardware/status")
    async def get_hardware_status():
        """获取硬件设备状态"""
        return {"status": "ok", "hardware": hardware_state.to_dict()}

    @app.websocket("/ws/hardware")
    async def hardware_websocket(websocket: WebSocket):
        """硬件设备 WebSocket 端点

        接收二进制数据格式：
        - 前 8 字节: 时间戳 (double, little-endian)
        - 后续字节: JPEG 图像数据

        接收 JSON 消息格式：
        - {"action": "heartbeat", ...}  心跳
        - {"action": "audio", "data": "base64..."}  音频数据
        - {"action": "status", ...}  硬件状态上报
        """
        await websocket.accept()
        conn_id = uuid.uuid4().hex[:8]

        try:
            # 接收硬件信息握手
            info_msg = await websocket.receive_text()
            try:
                info = json.loads(info_msg)
                print(f"[硬件] 收到握手信息: {info}")
            except json.JSONDecodeError:
                info = {}

            hardware_state.on_connect(conn_id, info)
            module_state._system_status["camera"] = True
            module_state._system_status["detection"] = "monitoring"

            # 发送确认
            await websocket.send_text(json.dumps({
                "action": "connected",
                "connection_id": conn_id,
                "message": "连接成功",
            }))

            # 主消息循环
            while True:
                try:
                    # 同时等待二进制和文本消息
                    message = await websocket.receive()

                    if message["type"] == "websocket.receive":
                        if "bytes" in message and message["bytes"] is not None:
                            # 二进制帧：时间戳 + JPEG
                            await _handle_video_frame(websocket, message["bytes"])
                        elif "text" in message and message["text"] is not None:
                            # 文本消息
                            await _handle_text_message(websocket, message["text"])

                except WebSocketDisconnect:
                    break
                except Exception as e:
                    print(f"[硬件] 处理消息错误: {e}")
                    continue

        except WebSocketDisconnect:
            print(f"[硬件] 设备断开: {conn_id}")
        except Exception as e:
            print(f"[硬件] 连接错误: {e}")
        finally:
            hardware_state.on_disconnect()
            module_state._system_status["camera"] = False
            module_state._system_status["detection"] = "idle"


async def _handle_video_frame(websocket: WebSocket, data: bytes):
    """处理视频帧二进制数据"""
    if len(data) < 8:
        return

    # 解析时间戳（前 8 字节，double 类型，little-endian）
    timestamp = struct.unpack('<d', data[:8])[0]

    # JPEG 数据
    jpeg_data = data[8:]

    # 解码为 numpy 数组
    nparr = np.frombuffer(jpeg_data, np.uint8)
    frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if frame is None:
        return

    # 更新硬件状态
    hardware_state.on_frame_received()

    # 送入环形缓冲区
    if module_state.buffer:
        module_state.buffer.push_frame(frame)

    # 姿态检测 + 跌倒初筛
    if module_state.pose_detector and module_state.fall_detector:
        try:
            pose_result = module_state.pose_detector.detect_absolute(frame)

            if pose_result and pose_result.landmarks is not None:
                h_img, w_img = pose_result.height, pose_result.width
                module_state._latest_landmarks = [
                    {
                        "x": float(lm[0] / w_img),
                        "y": float(lm[1] / h_img),
                        "z": float(lm[2]),
                        "visibility": float(
                            pose_result.visibility[i]
                            if pose_result.visibility is not None
                            else 1.0
                        ),
                    }
                    for i, lm in enumerate(pose_result.landmarks)
                ]

                result = module_state.fall_detector.update(pose_result)
                module_state._system_status["confidence"] = result["score"]

                if result["triggered"]:
                    module_state._system_status["detection"] = "suspicious"
                    now = time.time()

                    if not module_state.buffer._triggered:
                        module_state.buffer.trigger_save()
                        module_state.buffer.extend_buffer(extra_seconds=5.0)
                        module_state._extension_start_time = now
                        module_state._extension_active = True

                        print(f"[硬件][ALERT] 跌倒可疑触发! 得分={result['score']:.3f}")

                        # 推送报警
                        try:
                            loop = asyncio.get_event_loop()
                            if loop.is_running():
                                asyncio.run_coroutine_threadsafe(
                                    module_state.ws_manager.push_alert(
                                        level="high" if result["score"] >= 0.85 else "medium",
                                        message=f"[硬件] 跌倒可疑事件! 综合得分={result['score']:.3f}",
                                        timestamp=now,
                                    ),
                                    loop,
                                )
                        except RuntimeError:
                            pass

                    # 扩展期结束后触发精判
                    if module_state._extension_active and (now - module_state._extension_start_time >= 5.0):
                        module_state._extension_active = False
                        from .capture_controller import _trigger_qwen_judgement
                        _trigger_qwen_judgement()
                else:
                    if module_state._system_status["detection"] == "suspicious":
                        module_state.buffer.clear_trigger()
                        module_state._extension_active = False
                    module_state._system_status["detection"] = "monitoring"
            else:
                module_state._latest_landmarks = None

        except Exception as e:
            print(f"[硬件] 姿态检测失败: {e}")

    # 缓存最新帧供前端推送
    module_state._hardware_latest_frame = frame


async def _handle_text_message(websocket: WebSocket, text: str):
    """处理文本消息"""
    try:
        msg = json.loads(text)
    except json.JSONDecodeError:
        return

    action = msg.get("action", "")

    if action == "heartbeat":
        # 心跳
        hardware_state.on_heartbeat(msg.get("info"))
        await websocket.send_text(json.dumps({
            "action": "heartbeat_ack",
            "timestamp": time.time(),
        }))

    elif action == "audio":
        # 音频数据（base64 编码）
        import base64
        audio_b64 = msg.get("data", "")
        if audio_b64 and module_state.buffer:
            try:
                audio_data = base64.b64decode(audio_b64)
                # 转换为 numpy 数组（16bit PCM, 16kHz, 单声道）
                audio_np = np.frombuffer(audio_data, dtype=np.int16)
                module_state.buffer.push_audio(audio_np)
            except Exception as e:
                print(f"[硬件] 音频数据处理失败: {e}")

    elif action == "status":
        # 硬件状态上报
        hardware_state.on_heartbeat(msg.get("info"))

    elif action == "speak_ack":
        # TTS 播报确认
        print(f"[硬件] TTS 播报确认: {msg}")


async def send_speak_command(text: str):
    """向硬件端发送语音播报指令"""
    # TODO: 需要维护硬件端 WebSocket 连接引用
    # 当前实现仅打印日志
    print(f"[硬件] TTS 播报指令: {text}")
    return True
