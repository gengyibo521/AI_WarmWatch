"""
暖守 · 跌倒初筛算法模块
====================
基于髋部垂直速度和身高变化率的加权融合初筛算法。

公式参考:
  - 髋部垂直速度:  Vy = Δy_hip / Δt        (> 2.5 m/s 触发)
  - 身高变化率:     Hr = Δheight / height_baseline  (< 0.6 触发)
  - 综合得分:       score = w1 * f(Vy) + w2 * f(Hr)  (> 0.7 触发可疑)
"""

import time
import math
from collections import deque
from typing import Optional

import numpy as np

from pose_fall_detection.pose_detector import PoseResult, LandmarkIndex


class FallDetector:
    """
    跌倒初筛检测器。

    使用滑动窗口分析关键点序列，计算髋部速度和身高变化率，
    输出综合可疑得分。
    """

    def __init__(
        self,
        window_size: int = 15,              # 滑动窗口帧数
        hip_speed_threshold: float = 2.5,   # 髋部垂直速度阈值 (m/s)
        height_drop_threshold: float = 0.6, # 身高变化率阈值
        fusion_weight_speed: float = 0.5,   # 速度权重
        fusion_weight_height: float = 0.5,  # 身高权重
        trigger_score: float = 0.7,         # 触发可疑的综合得分阈值
        pixels_per_meter: float = 300.0,    # 像素/米 估算转换（可根据摄像头距离调整）
    ):
        self.window_size = window_size
        self.hip_speed_threshold = hip_speed_threshold
        self.height_drop_threshold = height_drop_threshold
        self.fusion_weight_speed = fusion_weight_speed
        self.fusion_weight_height = fusion_weight_height
        self.trigger_score = trigger_score
        self.pixels_per_meter = pixels_per_meter

        # 历史帧缓存 (deque of (timestamp, pose_result))
        self._history: deque = deque(maxlen=window_size)
        self._height_baseline: Optional[float] = None  # 站立时身高基线
        self._baseline_frames: int = 0                 # 已用于基线的帧数
        self._baseline_ready: bool = False             # 基线是否稳定

        # 上一次输出的结果
        self._last_score: float = 0.0
        self._last_triggered: bool = False

    # ── 核心检测 ──────────────────────────────────────────────

    def update(self, pose: PoseResult, timestamp: Optional[float] = None) -> dict:
        """
        输入一帧姿态检测结果，返回当前帧的初筛结果。

        Args:
            pose: 当前帧姿态检测结果
            timestamp: 时间戳（秒），默认使用 time.time()

        Returns:
            dict: {
                "score": float,           # 综合可疑得分 [0, 1]
                "triggered": bool,        # 是否达到触发阈值
                "hip_speed": float,       # 髋部垂直速度 (m/s)
                "height_ratio": float,    # 身高变化率
                "height_baseline": float, # 身高基线 (像素)
                "height_current": float,  # 当前身高 (像素)
                "hip_speed_score": float, # 速度子分数
                "height_score": float,    # 身高子分数
            }
        """
        if timestamp is None:
            timestamp = time.time()

        # 保存到历史
        self._history.append((timestamp, pose))

        # 初始化身高基线（取前 N 帧的最高身高作为站立基线）
        self._update_baseline(pose)

        # 如果基线未就绪或历史不足，返回默认值
        if not self._baseline_ready or len(self._history) < 3:
            return self._default_result()

        # 计算各项指标
        hip_speed, height_cur, height_ratio = self._compute_metrics()

        # 归一化打分
        hip_speed_score = self._normalize_speed(hip_speed)
        height_score = self._normalize_height(height_ratio)

        # 加权融合
        score = (
            self.fusion_weight_speed * hip_speed_score
            + self.fusion_weight_height * height_score
        )
        score = min(max(score, 0.0), 1.0)

        triggered = score >= self.trigger_score

        self._last_score = score
        self._last_triggered = triggered

        return {
            "score": round(score, 4),
            "triggered": triggered,
            "hip_speed": round(hip_speed, 4),
            "height_ratio": round(height_ratio, 4),
            "height_baseline": round(self._height_baseline, 2) if self._height_baseline else 0.0,
            "height_current": round(height_cur, 2),
            "hip_speed_score": round(hip_speed_score, 4),
            "height_score": round(height_score, 4),
        }

    # ── 指标计算 ──────────────────────────────────────────────

    def _compute_metrics(self):
        """从历史窗口计算髋部速度和身高变化率"""
        # --- 髋部垂直速度 ---
        # 取最新帧和窗口中间帧的髋部位置差
        hip_indices = [LandmarkIndex.LEFT_HIP, LandmarkIndex.RIGHT_HIP]

        # 提取历史中的有效帧
        valid_frames = []
        for ts, pose in self._history:
            if pose.landmarks is not None and pose.visibility is not None:
                # 检查髋部关键点可见
                vis = pose.visibility
                if vis[LandmarkIndex.LEFT_HIP] > 0.5 and vis[LandmarkIndex.RIGHT_HIP] > 0.5:
                    hip_y = float((pose.landmarks[LandmarkIndex.LEFT_HIP, 1] +
                                   pose.landmarks[LandmarkIndex.RIGHT_HIP, 1]) / 2.0)
                    valid_frames.append((ts, hip_y, pose))

        if len(valid_frames) < 2:
            return 0.0, 0.0, 1.0

        # 取最早和最晚两帧计算速度
        ts_early, hip_y_early, _ = valid_frames[0]
        ts_late, hip_y_late, pose_late = valid_frames[-1]
        dt = ts_late - ts_early
        if dt <= 0:
            return 0.0, 0.0, 1.0

        # 注意：图像坐标系 y 向下为正，跌倒时 hip_y 增大（位置下降）
        # 速度 = (Δy 像素) / dt / pixels_per_meter  (m/s)
        dy_pixel = hip_y_late - hip_y_early  # 正值表示下降
        hip_speed = abs(dy_pixel) / dt / self.pixels_per_meter

        # --- 身高变化率 ---
        height_cur = self._estimate_height(pose_late)
        if self._height_baseline and self._height_baseline > 0:
            height_ratio = height_cur / self._height_baseline
        else:
            height_ratio = 1.0

        return hip_speed, height_cur, height_ratio

    def _estimate_height(self, pose: PoseResult) -> float:
        """
        从关键点估算身高（像素）。
        使用鼻子到髋部中点 + 髋部到脚踝的近似。
        """
        if pose.landmarks is None:
            return 0.0

        lm = pose.landmarks
        vis = pose.visibility

        # 需要足够的关键点可见
        required = [
            LandmarkIndex.NOSE,
            LandmarkIndex.LEFT_HIP,
            LandmarkIndex.RIGHT_HIP,
            LandmarkIndex.LEFT_ANKLE,
            LandmarkIndex.RIGHT_ANKLE,
        ]
        for idx in required:
            if vis is not None and vis[idx] < 0.3:
                return 0.0

        # 上半身：鼻子 → 肩部中点 → 髋部中点
        nose = lm[LandmarkIndex.NOSE]
        left_shoulder = lm[LandmarkIndex.LEFT_SHOULDER]
        right_shoulder = lm[LandmarkIndex.RIGHT_SHOULDER]
        left_hip = lm[LandmarkIndex.LEFT_HIP]
        right_hip = lm[LandmarkIndex.RIGHT_HIP]
        left_ankle = lm[LandmarkIndex.LEFT_ANKLE]
        right_ankle = lm[LandmarkIndex.RIGHT_ANKLE]

        shoulder_mid = (left_shoulder[:2] + right_shoulder[:2]) / 2.0
        hip_mid = (left_hip[:2] + right_hip[:2]) / 2.0
        ankle_mid = (left_ankle[:2] + right_ankle[:2]) / 2.0

        # 估算身高 = 头部到髋部中点 + 髋部到脚踝（像素距离）
        head_to_hip = math.sqrt((nose[0] - hip_mid[0])**2 + (nose[1] - hip_mid[1])**2)
        hip_to_ankle = math.sqrt((hip_mid[0] - ankle_mid[0])**2 + (hip_mid[1] - ankle_mid[1])**2)

        # 比例因子：头部到髋部 ≈ 身高的 46%（粗略估计）
        height = (head_to_hip + hip_to_ankle) * 1.2

        return height

    def _update_baseline(self, pose: PoseResult):
        """
        更新身高基线。
        取前 30 帧中身高最高的值作为站立基线。
        """
        if self._baseline_ready:
            return

        height = self._estimate_height(pose)
        if height <= 0:
            return

        self._baseline_frames += 1

        # 取最高身高作为基线（认为人在站立时身高最大）
        if self._height_baseline is None or height > self._height_baseline:
            self._height_baseline = height

        # 至少 10 帧才认为基线稳定
        if self._baseline_frames >= 10:
            self._baseline_ready = True

    # ── 归一化 ────────────────────────────────────────────────

    @staticmethod
    def _normalize_speed(speed: float) -> float:
        """
        将髋部速度归一化到 [0, 1]。
        使用 sigmoid-like 曲线。
        """
        # 阈值 2.5 m/s 对应 0.5 分
        return 1.0 / (1.0 + math.exp(-(speed - 2.5) * 1.5))

    @staticmethod
    def _normalize_height(ratio: float) -> float:
        """
        将身高变化率归一化到 [0, 1]。
        比率越低（身高骤降），分数越高。
        """
        if ratio >= 1.0:
            return 0.0
        # 阈值 0.6 → 0.5 分
        return 1.0 / (1.0 + math.exp((ratio - 0.6) * 8.0))

    # ── 重置 ──────────────────────────────────────────────────

    def reset(self):
        """重置检测器状态（用于新场景/人员变化）"""
        self._history.clear()
        self._height_baseline = None
        self._baseline_frames = 0
        self._baseline_ready = False
        self._last_score = 0.0
        self._last_triggered = False

    # ── 辅助 ──────────────────────────────────────────────────

    def _default_result(self) -> dict:
        return {
            "score": 0.0,
            "triggered": False,
            "hip_speed": 0.0,
            "height_ratio": 1.0,
            "height_baseline": round(self._height_baseline, 2) if self._height_baseline else 0.0,
            "height_current": 0.0,
            "hip_speed_score": 0.0,
            "height_score": 0.0,
        }

    @property
    def last_score(self) -> float:
        return self._last_score

    @property
    def last_triggered(self) -> bool:
        return self._last_triggered

    @property
    def is_baseline_ready(self) -> bool:
        return self._baseline_ready
