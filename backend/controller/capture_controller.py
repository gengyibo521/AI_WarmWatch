"""
暖守 · 采集控制路由
===================
摄像头启动/停止、缓存状态查询，以及 Qwen 精判内部处理流程。
"""

import os
import uuid
import threading
import time
import asyncio

import psutil

from . import state as module_state
from ai_judgment.qwen_client import QwenJudgement, QwenAPIError
from streaming.buffer import save_clip_to_files

from media_capture.camera import Camera
from media_capture.audio import AudioCapture


def register_routes(app):

    # ── 设备发现 ────────────────────────────────────────────

    @app.get("/api/devices/cameras")
    async def list_cameras():
        """列出可用摄像头"""
        indices = Camera.list_cameras(max_tested=8)
        return {"status": "ok", "devices": [{"id": i, "name": f"摄像头 #{i}"} for i in indices]}

    @app.get("/api/devices/audio")
    async def list_audio_devices():
        """列出可用音频输入设备"""
        devices = AudioCapture.list_devices()
        return {"status": "ok", "devices": devices}

    # ── 设备配置 ────────────────────────────────────────────

    @app.get("/api/devices/config")
    async def get_device_config():
        """获取当前设备配置"""
        return {"status": "ok", "config": dict(module_state.device_config)}

    @app.post("/api/devices/config")
    async def set_device_config(body: dict):
        """设置设备配置"""
        if "source" in body:
            module_state.device_config["source"] = body["source"]
        if "camera_id" in body:
            module_state.device_config["camera_id"] = int(body["camera_id"])
        if "audio_device_index" in body:
            val = body["audio_device_index"]
            module_state.device_config["audio_device_index"] = int(val) if val is not None else None
        return {"status": "ok", "config": dict(module_state.device_config)}

    @app.post("/api/capture/start")
    async def api_start_capture():
        """启动音视频采集与检测"""
        _start_capture()
        return {"status": "ok", "message": "采集已启动"}

    @app.post("/api/capture/stop")
    async def api_stop_capture():
        """停止音视频采集与检测"""
        _stop_capture()
        return {"status": "ok", "message": "采集已停止"}

    @app.get("/api/buffer/stats")
    async def get_buffer_stats():
        """获取缓存状态"""
        if module_state.buffer is None:
            return {"status": "no_buffer"}
        stats = module_state.buffer.stats()
        return {"status": "ok", **stats}

    @app.get("/api/ws/stats")
    async def get_ws_stats():
        """获取 WebSocket 连接统计"""
        return {
            "status": "ok",
            "connections": module_state.ws_manager.count,
            "version": "3.0.0",
        }


# ── 内部函数 ────────────────────────────────────────────────────

def _init_modules():
    """初始化所有模块（延迟初始化，避免启动时因无摄像头报错）"""
    if module_state.pose_detector is None:
        try:
            from pose_fall_detection.pose_detector import PoseDetector
            module_state.pose_detector = PoseDetector(model_complexity=1)
        except RuntimeError as e:
            print(f"[WARN] MediaPipe 未安装: {e}")
    if module_state.fall_detector is None:
        from pose_fall_detection.fall_detector import FallDetector
        module_state.fall_detector = FallDetector()
    if module_state.buffer is None:
        from streaming.buffer import RingBuffer
        module_state.buffer = RingBuffer(video_duration=5.0, audio_duration=5.0)
    if module_state.qwen_client is None:
        try:
            from ai_judgment.qwen_client import QwenClient
            module_state.qwen_client = QwenClient()
            print(f"[INFO] Qwen 精判客户端已初始化 (模型: {module_state.qwen_client.model})")
        except Exception as e:
            print(f"[WARN] Qwen 客户端初始化失败: {e}")


def _start_capture():
    """启动采集流水线"""
    if module_state._capture_running:
        return
    module_state._capture_running = True
    module_state._capture_thread = threading.Thread(target=_capture_loop, daemon=True)
    module_state._capture_thread.start()
    module_state._system_status["running"] = True


def _stop_capture():
    """停止采集流水线"""
    module_state._capture_running = False
    if module_state.camera:
        module_state.camera.stop()
        module_state.camera = None
    if module_state.audio:
        module_state.audio.stop()
        module_state.audio = None
    module_state._system_status["running"] = False


def _capture_loop():
    """后台采集 + 检测 + 缓存主循环"""
    _init_modules()

    # 使用设备配置
    cfg = module_state.device_config

    if cfg["source"] == "hardware":
        print("[INFO] 硬件设备模式 — 等待行空板接入")
        # 硬件模式下，由 hardware_controller 接收帧并处理
        # 这里仅初始化检测模块
        module_state._system_status["camera"] = False
        module_state._system_status["detection"] = "idle"
        module_state._capture_running = False
        return

    # 初始化摄像头
    cam_id = cfg["camera_id"]
    module_state.camera = Camera(camera_id=cam_id, width=640, height=480, fps=30)
    if not module_state.camera.open():
        print(f"[ERROR] 无法打开摄像头 #{cam_id}")
        module_state._system_status["camera"] = False
        return

    module_state._system_status["camera"] = True
    module_state._system_status["detection"] = "monitoring"
    module_state.camera.start()

    # 启动音频
    try:
        audio_idx = cfg["audio_device_index"]
        module_state.audio = AudioCapture(device_index=audio_idx, sample_rate=16000)
        module_state.audio.start()
    except Exception as e:
        print(f"[WARN] 音频采集启动失败（不影响主功能）: {e}")
        module_state.audio = None

    last_alert_time = 0.0

    while module_state._capture_running:
        frame = module_state.camera.read()
        if frame is None:
            time.sleep(0.01)
            continue

        if module_state.buffer:
            module_state.buffer.push_frame(frame)

        # MediaPipe 姿态检测
        if module_state.pose_detector and module_state.fall_detector and module_state.buffer:
            pose_result = None
            try:
                pose_result = module_state.pose_detector.detect_absolute(frame)
            except Exception as e:
                print(f"[WARN] 姿态检测失败: {e}")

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
                        saved = module_state.buffer.trigger_save()
                        module_state.buffer.extend_buffer(extra_seconds=5.0)

                        module_state._extension_start_time = now
                        module_state._extension_active = True

                        print(f"[ALERT] 跌倒可疑触发! 得分={result['score']:.3f}, "
                              f"缓存 {len(saved['video_frames'])} 帧视频, "
                              f"{len(saved['audio_chunks'])} 块音频, "
                              f"扩展缓存中... (5s)")

                        if now - last_alert_time >= 3.0:
                            last_alert_time = now
                            level = "high" if result["score"] >= 0.85 else "medium"
                            try:
                                loop = asyncio.get_event_loop()
                                if loop.is_running():
                                    asyncio.run_coroutine_threadsafe(
                                        module_state.ws_manager.push_alert(
                                            level=level,
                                            message=f"跌倒可疑事件! 综合得分={result['score']:.3f}",
                                            timestamp=now,
                                        ),
                                        loop,
                                    )
                            except RuntimeError:
                                pass

                    if module_state._extension_active and (now - module_state._extension_start_time >= 5.0):
                        module_state._extension_active = False
                        _trigger_qwen_judgement()
                else:
                    if module_state._system_status["detection"] == "suspicious":
                        module_state.buffer.clear_trigger()
                        module_state._extension_active = False
                    module_state._system_status["detection"] = "monitoring"
            else:
                module_state._latest_landmarks = None

        # 采集音频
        if module_state.audio and module_state.buffer:
            chunk = module_state.audio.read_chunk()
            if chunk is not None:
                module_state.buffer.push_audio(chunk)

        # 系统指标
        now = time.time()
        if now - _capture_loop._last_stat_time >= 1.0:
            _capture_loop._last_stat_time = now
            module_state._system_status["cpu"] = round(psutil.cpu_percent(interval=0), 1)
            module_state._system_status["memory"] = round(psutil.virtual_memory().percent, 1)

    # 退出清理
    module_state._system_status["camera"] = False
    module_state._system_status["detection"] = "idle"
    module_state._extension_active = False


_capture_loop._last_stat_time = 0.0


# ── Qwen 精判 ───────────────────────────────────────────────────

def _trigger_qwen_judgement():
    """扩展期结束后，在后台线程中执行 Qwen 精判流程"""
    if module_state.buffer is None:
        return

    clip_data = module_state.buffer.collect_full_clip()
    if clip_data is None:
        print("[Qwen] 无法收集缓存片段，跳过精判")
        return

    trigger_time = clip_data.get("trigger_time", time.time())

    if module_state.event_manager.should_skip_judge(trigger_time):
        print(f"[Qwen] 防重复触发，跳过精判")
        module_state.buffer.clear_trigger()
        return

    module_state._judge_thread = threading.Thread(
        target=_qwen_judge_worker,
        args=(clip_data, trigger_time),
        daemon=True,
    )
    module_state._judge_thread.start()


def _qwen_judge_worker(clip_data: dict, trigger_time: float):
    """Qwen 精判后台工作线程"""
    event_id = uuid.uuid4().hex[:12]
    print(f"[Qwen] 开始精判事件 {event_id} ...")

    # 1. 导出缓存为文件
    try:
        files = save_clip_to_files(clip_data, sample_rate=16000)
        print(f"[Qwen] 缓存已导出: video={files['duration_sec']}s, fps={files['fps']}")
    except Exception as e:
        print(f"[Qwen] 缓存导出失败: {e}")
        module_state.buffer.clear_trigger()
        return

    # 2. 检查 Qwen 客户端
    if module_state.qwen_client is None:
        print("[Qwen] Qwen 客户端未初始化，跳过精判")
        fake = QwenJudgement(
            is_fall=True,
            confidence=0.85,
            urgency="medium",
            description="[模拟] 初筛得分较高，精判客户端未配置",
            elapsed_sec=0.0,
        )
        module_state.event_manager.record_judgement(event_id, trigger_time, fake)
        _push_judgement_result_ws(fake, trigger_time)
        f_video_path = files.get("video_path", "")
        f_clip_name = os.path.basename(f_video_path) if f_video_path else ""
        module_state.alerter.alert(
            level="medium",
            message=f"⚠️ 模拟跌倒 | 置信度: {fake.confidence:.1%}",
            event_id=event_id,
            confidence=fake.confidence,
            description=fake.description,
            video_path=f_video_path,
            audio_text=fake.audio_text,
        )
        try:
            module_state.database.insert_event(
                level="medium",
                confidence=fake.confidence,
                description=fake.description,
                video_path=f_clip_name,
                audio_text=fake.audio_text,
            )
        except Exception as e:
            print(f"[DB] fake judgement 持久化失败: {e}")
        module_state.buffer.clear_trigger()
        return

    # 3. 调用 Qwen API
    try:
        judgement = module_state.qwen_client.judge(video_path=files["video_path"])
    except QwenAPIError as e:
        print(f"[Qwen] API 调用失败: {e}")
        judgement = QwenJudgement(
            is_fall=True,
            confidence=0.7,
            urgency="medium",
            description=f"Qwen API 调用失败, 使用初筛结果降级: {e}",
            elapsed_sec=0.0,
        )

    # 4. 记录结果
    module_state.event_manager.record_judgement(event_id, trigger_time, judgement)
    print(f"[Qwen] 精判完成: is_fall={judgement.is_fall}, "
          f"confidence={judgement.confidence:.3f}, "
          f"urgency={judgement.urgency}, "
          f"耗时={judgement.elapsed_sec:.1f}s")

    alert_level = judgement.urgency
    video_full_path = files.get("video_path", "")
    video_clip_name = os.path.basename(video_full_path) if video_full_path else ""

    # 分级报警（包含音频识别文字）
    module_state.alerter.alert(
        level=alert_level,
        message=f"{'⚠️ 跌倒' if judgement.is_fall else '✅ 误报'} | 置信度: {judgement.confidence:.1%}",
        event_id=event_id,
        confidence=judgement.confidence,
        description=judgement.description,
        video_path=video_full_path,
        audio_text=judgement.audio_text,
    )

    # 持久化（包含音频识别文字）
    try:
        module_state.database.insert_event(
            level=alert_level,
            confidence=judgement.confidence,
            description=judgement.description,
            video_path=video_clip_name,
            audio_text=judgement.audio_text,
        )
    except Exception as e:
        print(f"[DB] 事件持久化失败: {e}")

    # 5. WebSocket 推送
    _push_judgement_result_ws(judgement, trigger_time, event_id)
    module_state.buffer.clear_trigger()
    _cleanup_clip_files()


def _push_judgement_result_ws(judgement, trigger_time: float, event_id: str = ""):
    """通过 WebSocket 推送精判结果（包含音频识别文字）"""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.run_coroutine_threadsafe(
                module_state.ws_manager.push_judgement(
                    is_fall=judgement.is_fall,
                    confidence=judgement.confidence,
                    urgency=judgement.urgency,
                    description=judgement.description,
                    elapsed_sec=judgement.elapsed_sec,
                    event_id=event_id,
                    timestamp=trigger_time,
                    audio_text=judgement.audio_text,
                ),
                loop,
            )
            asyncio.run_coroutine_threadsafe(
                module_state.ws_manager.push_alert(
                    level=judgement.urgency,
                    message=(
                        f"[精判] {'⚠️ 跌倒' if judgement.is_fall else '✅ 误报'}"
                        f" | 置信度: {judgement.confidence:.1%}"
                        f" | {judgement.description}"
                    ),
                    timestamp=trigger_time,
                ),
                loop,
            )
    except RuntimeError:
        pass


def _cleanup_clip_files(keep_latest: int = 10):
    """清理旧的临时片段文件，保留最新的 N 个"""
    from streaming.buffer import _CLIP_OUTPUT_DIR

    if not os.path.isdir(_CLIP_OUTPUT_DIR):
        return
    try:
        files = [
            f for f in os.listdir(_CLIP_OUTPUT_DIR)
            if f.endswith((".mp4", ".wav"))
        ]
        files.sort(key=lambda f: os.path.getmtime(os.path.join(_CLIP_OUTPUT_DIR, f)))
        while len(files) > keep_latest * 2:
            old = files.pop(0)
            os.remove(os.path.join(_CLIP_OUTPUT_DIR, old))
    except Exception:
        pass
