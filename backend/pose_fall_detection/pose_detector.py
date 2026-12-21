"""
暖守 · MediaPipe Pose 关键点检测模块
=============================
使用 MediaPipe Pose 提取人体 33 个关键点坐标，供跌倒初筛使用。
"""

import threading
from typing import Optional, NamedTuple

import cv2
import numpy as np

try:
    import mediapipe as mp
    _HAS_MEDIAPIPE = True
except ImportError:
    _HAS_MEDIAPIPE = False


# MediaPipe Pose 关键点索引（常用）
class LandmarkIndex:
    """MediaPipe Pose 33 个关键点中与跌倒检测相关的索引"""
    NOSE = 0
    LEFT_EYE_INNER = 1
    LEFT_EYE = 2
    LEFT_EYE_OUTER = 3
    RIGHT_EYE_INNER = 4
    RIGHT_EYE = 5
    RIGHT_EYE_OUTER = 6
    LEFT_EAR = 7
    RIGHT_EAR = 8
    MOUTH_LEFT = 9
    MOUTH_RIGHT = 10
    LEFT_SHOULDER = 11
    RIGHT_SHOULDER = 12
    LEFT_ELBOW = 13
    RIGHT_ELBOW = 14
    LEFT_WRIST = 15
    RIGHT_WRIST = 16
    LEFT_PINKY = 17
    RIGHT_PINKY = 18
    LEFT_INDEX = 19
    RIGHT_INDEX = 20
    LEFT_THUMB = 21
    RIGHT_THUMB = 22
    LEFT_HIP = 23
    RIGHT_HIP = 24
    LEFT_KNEE = 25
    RIGHT_KNEE = 26
    LEFT_ANKLE = 27
    RIGHT_ANKLE = 28
    LEFT_HEEL = 29
    RIGHT_HEEL = 30
    LEFT_FOOT_INDEX = 31
    RIGHT_FOOT_INDEX = 32


class PoseResult(NamedTuple):
    """单帧姿态检测结果"""
    landmarks: Optional[np.ndarray]   # shape (33, 3) → (x, y, z)，坐标归一化 [0,1]
    visibility: Optional[np.ndarray]  # shape (33,)  每个关键点的可见度
    score: float                      # 检测置信度
    width: int                        # 原图宽度
    height: int                       # 原图高度


class PoseDetector:
    """MediaPipe Pose 检测器封装"""

    def __init__(
        self,
        model_complexity: int = 1,       # 0=lite, 1=full, 2=heavy
        min_detection_confidence: float = 0.5,
        min_tracking_confidence: float = 0.5,
        enable_segmentation: bool = False,
    ):
        if not _HAS_MEDIAPIPE:
            raise RuntimeError("MediaPipe 未安装，请先 pip install mediapipe")

        self._pose = mp.solutions.pose.Pose(
            model_complexity=model_complexity,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence,
            enable_segmentation=enable_segmentation,
        )
        self._lock = threading.Lock()

    def detect(self, frame: np.ndarray) -> PoseResult:
        """
        对一帧图像进行姿态检测。

        Args:
            frame: BGR 图像 (H, W, 3)

        Returns:
            PoseResult: 包含关键点坐标、可见度、置信度等信息
        """
        h, w = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        with self._lock:
            results = self._pose.process(rgb)

        if not results.pose_landmarks:
            return PoseResult(
                landmarks=None,
                visibility=None,
                score=0.0,
                width=w,
                height=h,
            )

        # 提取 33 个关键点 (x, y, z)
        landmarks = np.array([
            [lm.x, lm.y, lm.z]
            for lm in results.pose_landmarks.landmark
        ], dtype=np.float32)

        # 提取可见度
        visibility = np.array([
            lm.visibility
            for lm in results.pose_landmarks.landmark
        ], dtype=np.float32)

        # 综合置信度 = 所有关键点可见度均值
        score = float(np.mean(visibility))

        return PoseResult(
            landmarks=landmarks,
            visibility=visibility,
            score=score,
            width=w,
            height=h,
        )

    def detect_absolute(self, frame: np.ndarray) -> PoseResult:
        """
        检测并返回像素坐标 (x * w, y * h, z)。

        Returns:
            PoseResult 中 landmarks 为像素坐标 (33, 3)
        """
        result = self.detect(frame)
        if result.landmarks is not None:
            landmarks_px = result.landmarks.copy()
            landmarks_px[:, 0] *= result.width   # x → 像素
            landmarks_px[:, 1] *= result.height  # y → 像素
            return PoseResult(
                landmarks=landmarks_px,
                visibility=result.visibility,
                score=result.score,
                width=result.width,
                height=result.height,
            )
        return result

    def draw_landmarks(self, frame: np.ndarray, result: PoseResult) -> np.ndarray:
        """
        在图像上绘制关键点和骨架连接线。

        Args:
            frame: 原图
            result: 检测结果

        Returns:
            绘制后的图像
        """
        if result.landmarks is None:
            return frame

        # 重新归一化回 [0,1] 用于 mediapipe 绘图
        h, w = frame.shape[:2]
        vis_frame = frame.copy()

        # MediaPipe 绘图函数需要归一化坐标
        mp_drawing = mp.solutions.drawing_utils
        mp_pose = mp.solutions.pose

        # 构建 normalized landmarks 用于绘图
        class FakeLandmark:
            def __init__(self, x, y, z, visibility):
                self.x = x
                self.y = y
                self.z = z
                self.visibility = visibility

        class FakeLandmarkList:
            def __init__(self, landmarks):
                self.landmark = landmarks

        # 生成归一化坐标 (如果传入的是像素坐标，需要重新归一化)
        if result.landmarks.max() > 1.0:
            norm_landmarks = []
            for i in range(33):
                norm_landmarks.append(FakeLandmark(
                    x=float(result.landmarks[i, 0] / result.width),
                    y=float(result.landmarks[i, 1] / result.height),
                    z=float(result.landmarks[i, 2]),
                    visibility=float(result.visibility[i]) if result.visibility is not None else 1.0,
                ))
        else:
            norm_landmarks = []
            for i in range(33):
                norm_landmarks.append(FakeLandmark(
                    x=float(result.landmarks[i, 0]),
                    y=float(result.landmarks[i, 1]),
                    z=float(result.landmarks[i, 2]),
                    visibility=float(result.visibility[i]) if result.visibility is not None else 1.0,
                ))

        landmark_list = FakeLandmarkList(norm_landmarks)

        mp_drawing.draw_landmarks(
            vis_frame,
            landmark_list,
            mp_pose.POSE_CONNECTIONS,
            mp_drawing.DrawingSpec(color=(0, 255, 0), thickness=2, circle_radius=2),
            mp_drawing.DrawingSpec(color=(0, 0, 255), thickness=2),
        )

        return vis_frame

    def close(self):
        """释放资源"""
        self._pose.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
