"""
暖守 · 视频上传分析路由
=======================
上传视频进行跌倒初筛 + Qwen 多模态精判。
"""

import os
import uuid
import time
import shutil
import asyncio

from fastapi import UploadFile, File

from . import state as module_state
from ai_judgment.qwen_client import QwenJudgement


def register_routes(app):
    @app.post("/api/analyze/video")
    async def analyze_video(file: UploadFile = File(...)):
        """
        上传视频进行跌倒初筛 + Qwen 多模态精判。

        流程:
          1. PoseDetector + FallDetector 逐帧初筛
          2. 若初筛触发，保存视频文件
          3. 调用 QwenClient.judge() 多模态精判
          4. 记录结果到 EventManager
          5. WebSocket 推送精判结果
          6. 返回初筛 + 精判完整结果
        """
        # 延迟初始化
        if module_state.pose_detector is None or module_state.fall_detector is None:
            try:
                _init_modules_for_analyze()
            except RuntimeError as e:
                return {"status": "error", "message": str(e)}

        # 保存上传文件
        ext = os.path.splitext(file.filename or "video.mp4")[1] or ".mp4"
        save_name = f"{uuid.uuid4().hex}{ext}"
        save_path = os.path.join(module_state.UPLOAD_DIR, save_name)
        content = await file.read()
        with open(save_path, "wb") as f:
            f.write(content)

        try:
            # 1. 初筛
            module_state.fall_detector.reset()
            from ai_judgment.analyze_video import analyze_video_file
            screening = analyze_video_file(save_path, module_state.pose_detector, module_state.fall_detector)

            result = {
                "screening": screening,
                "judgement": None,
            }

            # 2. 初筛触发 → Qwen 精判
            if screening.get("triggered") and module_state.qwen_client is not None:
                trigger_time = time.time()
                event_id = uuid.uuid4().hex[:12]
                print(f"[上传分析] 初筛触发, 调用 Qwen 精判...")

                try:
                    judgement = module_state.qwen_client.judge(video_path=save_path)
                except Exception as e:
                    print(f"[上传分析] Qwen 精判失败: {e}")
                    judgement = QwenJudgement(
                        is_fall=True,
                        confidence=0.7,
                        urgency="medium",
                        description=f"Qwen 精判失败, 基于初筛结果降级: {e}",
                        elapsed_sec=0.0,
                    )

                # 3. 记录到 EventManager
                module_state.event_manager.record_judgement(event_id, trigger_time, judgement)
                print(f"[上传分析] 精判完成: is_fall={judgement.is_fall}, confidence={judgement.confidence:.3f}")

                # 复制视频到 clips/ 目录持久保存
                clip_save_name = f"upload_{uuid.uuid4().hex[:12]}.mp4"
                clip_save_path = os.path.join(module_state._CLIPS_DIR, clip_save_name)
                try:
                    shutil.copy2(save_path, clip_save_path)
                except Exception as e:
                    print(f"[上传分析] 复制视频到 clips/ 失败: {e}")
                    clip_save_name = ""

                # 报警（包含音频识别文字）
                module_state.alerter.alert(
                    level=judgement.urgency,
                    message=f"{'⚠️ 跌倒' if judgement.is_fall else '✅ 误报'} | 置信度: {judgement.confidence:.1%}",
                    event_id=event_id,
                    confidence=judgement.confidence,
                    description=judgement.description,
                    video_path=clip_save_path or save_path,
                    audio_text=judgement.audio_text,
                )

                # 持久化（包含音频识别文字）
                try:
                    module_state.database.insert_event(
                        level=judgement.urgency,
                        confidence=judgement.confidence,
                        description=judgement.description,
                        video_path=clip_save_name,
                        audio_text=judgement.audio_text,
                    )
                except Exception as e:
                    print(f"[DB] 上传分析持久化失败: {e}")

                # 4. WebSocket 推送精判结果（包含音频识别文字）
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

                result["judgement"] = judgement.to_dict()

            return {
                "status": "ok",
                "filename": file.filename,
                "result": result,
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}
        finally:
            try:
                os.remove(save_path)
            except OSError:
                pass


def _init_modules_for_analyze():
    """初始化与 analyze 相关的模块（同 capture 的 _init_modules）"""
    if module_state.pose_detector is None:
        try:
            from pose_fall_detection.pose_detector import PoseDetector
            module_state.pose_detector = PoseDetector(model_complexity=1)
        except RuntimeError as e:
            raise RuntimeError(f"姿态检测器初始化失败: {e}")
    if module_state.fall_detector is None:
        from pose_fall_detection.fall_detector import FallDetector
        module_state.fall_detector = FallDetector()
    if module_state.qwen_client is None:
        try:
            from ai_judgment.qwen_client import QwenClient
            module_state.qwen_client = QwenClient()
        except Exception as e:
            print(f"[WARN] Qwen 客户端初始化失败: {e}")
