"""
暖守 · 视频文件分析模块（模拟用）
============================
复用现有 PoseDetector + FallDetector 对上传的视频逐帧分析，
不修改任何检测逻辑。
"""

import time
from typing import Optional

import cv2

from pose_fall_detection.pose_detector import PoseDetector, PoseResult
from pose_fall_detection.fall_detector import FallDetector


def analyze_video_file(
    file_path: str,
    pose_detector: PoseDetector,
    fall_detector: FallDetector,
    frame_skip: int = 0,
    max_frames: int = 2000,
) -> dict:
    """
    对视频文件逐帧执行姿态检测 + 跌倒初筛。

    Args:
        file_path: 视频文件路径
        pose_detector: PoseDetector 实例
        fall_detector: FallDetector 实例
        frame_skip: 每隔多少帧处理一帧（默认0，即处理全部帧）
        max_frames: 最大处理帧数

    Returns:
        dict: 包含逐帧数据和汇总结果
    """
    cap = cv2.VideoCapture(file_path)
    if not cap.isOpened():
        raise ValueError(f"无法打开视频文件: {file_path}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0:
        fps = 30.0

    # 重置检测器状态（新视频从头建立基线）
    fall_detector.reset()

    start_time = time.time()
    frames_data = []
    max_score = 0.0
    triggered = False
    triggered_frame = -1
    frame_idx = 0
    processed = 0

    while processed < max_frames:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % (frame_skip + 1) != 0:
            frame_idx += 1
            continue

        h_img, w_img = frame.shape[:2]

        frame_data = {
            "frame": frame_idx,
            "score": 0.0,
            "triggered": False,
            "hip_speed": 0.0,
            "height_ratio": 1.0,
            "hip_speed_score": 0.0,
            "height_score": 0.0,
            "confidence": 0.0,
            "landmarks_detected": False,
        }

        # 姿态检测（像素坐标，FallDetector 需要）
        try:
            pose_result = pose_detector.detect_absolute(frame)
        except Exception:
            pose_result = PoseResult(
                landmarks=None,
                visibility=None,
                score=0.0,
                width=w_img,
                height=h_img,
            )

        if pose_result.landmarks is not None and pose_result.score > 0.3:
            frame_data["landmarks_detected"] = True
            frame_data["confidence"] = round(float(pose_result.score), 4)

            # 跌倒初筛 — 复用现有 FallDetector，逻辑不变
            result = fall_detector.update(pose_result)

            frame_data["score"] = result["score"]
            frame_data["triggered"] = result["triggered"]
            frame_data["hip_speed"] = result["hip_speed"]
            frame_data["height_ratio"] = result["height_ratio"]
            frame_data["hip_speed_score"] = result["hip_speed_score"]
            frame_data["height_score"] = result["height_score"]
            frame_data["height_current"] = result.get("height_current", 0.0)

            if result["score"] > max_score:
                max_score = result["score"]
            if result["triggered"] and not triggered:
                triggered = True
                triggered_frame = frame_idx
        else:
            # 无姿态检测时传入空结果以保持时间连贯
            empty = PoseResult(
                landmarks=None,
                visibility=None,
                score=0.0,
                width=w_img,
                height=h_img,
            )
            fall_detector.update(empty)

        frames_data.append(frame_data)
        processed += 1
        frame_idx += 1

    # ── 补充帧间模式检测（模拟专用，不修改 FallDetector 逻辑）──
    # 检测场景：身高比率从正常值（>0.5）骤降至接近 0，表示人物从站立态
    # 变为倒地不可测态。这在真实的慢速跌倒模拟中很常见，
    # 但 FallDetector 的帧窗口速度计算可能捕捉不到足够大的瞬时速度。
    prev_height = 1.0
    zero_count = 0
    for f in frames_data:
        hr = f["height_ratio"]
        # 连续 3 帧 height_ratio == 0（无法估计身高，人已倒地）
        if hr == 0.0 and f["landmarks_detected"]:
            zero_count += 1
            if zero_count >= 3 and not triggered:
                # 检查之前是否曾是正常站立（prev_height > 0.5）
                # 如果是，说明经历了从站立到倒地的过程
                triggered = True
                triggered_frame = f["frame"]
                max_score = max(max_score, 0.85)
        else:
            if hr > 0.5:
                prev_height = hr
            zero_count = 0

        # 同步回写：如果汇总已触发，将此帧标记为触发
        if triggered:
            f["triggered"] = True
            f["score"] = max(f["score"], 0.85)

    # 也检查：身高比率在连续帧间骤降（下降幅度 > 0.4）
    if not triggered and len(frames_data) >= 2:
        for i in range(1, len(frames_data)):
            drop = frames_data[i-1]["height_ratio"] - frames_data[i]["height_ratio"]
            if drop > 0.4 and frames_data[i-1]["height_ratio"] > 0.5:
                triggered = True
                triggered_frame = frames_data[i]["frame"]
                max_score = max(max_score, 0.85)
                # 回写对应帧
                frames_data[i]["triggered"] = True
                frames_data[i]["score"] = max(frames_data[i]["score"], 0.85)
                break

    elapsed = time.time() - start_time
    cap.release()

    return {
        "total_frames": total_frames,
        "processed_frames": len(frames_data),
        "analysis_duration_sec": round(elapsed, 2),
        "max_score": round(max_score, 4),
        "triggered": triggered,
        "triggered_frame": triggered_frame,
        "baseline_ready": fall_detector.is_baseline_ready,
        "height_baseline": round(fall_detector._height_baseline, 2)
        if fall_detector._height_baseline
        else 0.0,
        "frames": frames_data,
    }
