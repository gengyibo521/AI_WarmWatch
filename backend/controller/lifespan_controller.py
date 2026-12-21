"""
暖守 · 应用生命周期事件
=======================
启动/关闭时后台任务管理（帧推送循环、资源清理）。
"""

import time
import asyncio

from . import state as module_state


def register_routes(app):
    @app.on_event("startup")
    async def startup():
        """启动后台帧推送循环"""
        module_state._frame_push_task = asyncio.create_task(_frame_push_loop())
        print("[启动] 后台帧推送循环已启动")

    @app.on_event("shutdown")
    async def shutdown():
        """停止后台任务并清理资源"""
        from .capture_controller import _stop_capture

        _stop_capture()
        if module_state._frame_push_task:
            module_state._frame_push_task.cancel()
            try:
                await module_state._frame_push_task
            except asyncio.CancelledError:
                pass
        if module_state.qwen_client:
            module_state.qwen_client.close()
        print("[关闭] 服务已停止")


async def _frame_push_loop():
    """
    后台协程：当摄像头运行时，持续以 ~10fps 推送视频帧到 WebSocket 客户端。
    同时每秒推送一次系统状态。
    """
    last_status_time = 0.0
    last_frame_time = 0.0
    frame_interval = 1.0 / 10  # 10 fps

    while True:
        try:
            now = time.time()

            # 推送视频帧
            if (
                module_state.camera is not None
                and module_state.camera.is_running
                and module_state.ws_manager.count > 0
                and now - last_frame_time >= frame_interval
            ):
                frame = module_state.camera.read()
                if frame is not None:
                    await module_state.ws_manager.push_frame(
                        frame,
                        timestamp=now,
                        landmarks=module_state._latest_landmarks,
                    )
                last_frame_time = now

            # 推送硬件端视频帧
            elif (
                module_state.device_config.get("source") == "hardware"
                and module_state._hardware_latest_frame is not None
                and module_state.ws_manager.count > 0
                and now - last_frame_time >= frame_interval
            ):
                frame = module_state._hardware_latest_frame
                await module_state.ws_manager.push_frame(
                    frame,
                    timestamp=now,
                    landmarks=module_state._latest_landmarks,
                )
                last_frame_time = now

            # 推送系统状态（~1Hz）
            if now - last_status_time >= 1.0:
                last_status_time = now
                state = module_state.get_detection_state()
                confidence = module_state._system_status.get("confidence", 0.0)
                await module_state.ws_manager.push_status(state, confidence, timestamp=now)

            await asyncio.sleep(0.05)  # 50ms 轮询间隔

        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[帧推送循环] 错误: {e}")
            await asyncio.sleep(0.1)
