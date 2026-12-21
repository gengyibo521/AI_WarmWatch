"""
暖守 · 循环缓存模块（环形缓冲区）
============================
提供固定时长的视频帧和音频块环形缓存，支持触发时保存前后片段。
默认缓存 5 秒（视频帧 + 音频），触发后可扩展至前后各 5 秒（共 10 秒）。
支持将触发缓存导出为视频+音频文件，供 Qwen API 精判。
"""

import os
import time
import wave
import threading
import uuid
import subprocess
from collections import deque
from typing import Optional

import cv2
import numpy as np

# ffmpeg 可执行文件路径（可通过环境变量 FFMPEG_PATH 覆盖）
FFMPEG_PATH = os.environ.get(
    "FFMPEG_PATH",
    r"D:\myApp\ffmpeg\ffmpeg-8.1-essentials_build\bin\ffmpeg.exe",
)


class FrameData:
    """缓存中的单帧数据"""
    __slots__ = ("timestamp", "image")

    def __init__(self, timestamp: float, image: np.ndarray):
        self.timestamp = timestamp
        self.image = image


class AudioData:
    """缓存中的音频块数据"""
    __slots__ = ("timestamp", "samples")

    def __init__(self, timestamp: float, samples: np.ndarray):
        self.timestamp = timestamp
        self.samples = samples


class RingBuffer:
    """
    环形缓冲区，分别存储视频帧和音频块。

    Args:
        video_duration: 视频缓存时长（秒）
        audio_duration: 音频缓存时长（秒）
        max_frames: 最大视频帧数（防止内存溢出）
        max_audio_chunks: 最大音频块数
    """

    def __init__(
        self,
        video_duration: float = 5.0,
        audio_duration: float = 5.0,
        max_frames: int = 300,
        max_audio_chunks: int = 500,
    ):
        self.video_duration = video_duration
        self.audio_duration = audio_duration
        self.max_frames = max_frames
        self.max_audio_chunks = max_audio_chunks

        self._video_buffer: deque[FrameData] = deque(maxlen=max_frames)
        self._audio_buffer: deque[AudioData] = deque(maxlen=max_audio_chunks)
        self._lock = threading.Lock()

        # 触发保存相关
        self._triggered = False
        self._trigger_time: Optional[float] = None

    # ── 写入 ──────────────────────────────────────────────────

    def push_frame(self, image: np.ndarray, timestamp: Optional[float] = None):
        """写入一帧视频"""
        if timestamp is None:
            timestamp = time.time()
        with self._lock:
            self._video_buffer.append(FrameData(timestamp, image))
            self._trim(self._video_buffer, self.video_duration)

    def push_audio(self, samples: np.ndarray, timestamp: Optional[float] = None):
        """写入一个音频块"""
        if timestamp is None:
            timestamp = time.time()
        with self._lock:
            self._audio_buffer.append(AudioData(timestamp, samples))
            self._trim(self._audio_buffer, self.audio_duration)

    def _trim(self, buffer: deque, duration: float):
        """裁剪超时数据"""
        if not buffer:
            return
        cutoff = time.time() - duration
        while buffer and buffer[0].timestamp < cutoff:
            buffer.popleft()

    # ── 读取 ──────────────────────────────────────────────────

    def get_video_frames(self) -> list[FrameData]:
        """获取所有缓存的视频帧（最近 duration 秒）"""
        with self._lock:
            return list(self._video_buffer)

    def get_audio_chunks(self) -> list[AudioData]:
        """获取所有缓存的音频块"""
        with self._lock:
            return list(self._audio_buffer)

    def get_video_frames_since(self, since: float) -> list[FrameData]:
        """获取从指定时间戳开始的视频帧"""
        with self._lock:
            return [f for f in self._video_buffer if f.timestamp >= since]

    # ── 触发保存 ─────────────────────────────────────────────

    def trigger_save(self) -> dict:
        """
        触发保存：锁定当前缓存内容，并返回前后各 5 秒的数据。

        Returns:
            dict: {
                "video_frames": list[FrameData],
                "audio_chunks": list[AudioData],
                "start_time": float,
                "end_time": float,
            }
        """
        now = time.time()
        self._triggered = True
        self._trigger_time = now

        with self._lock:
            # 取触发时间前 5 秒到当前的数据
            cutoff = now - self.video_duration

            video_frames = [f for f in self._video_buffer if f.timestamp >= cutoff]
            audio_chunks = [a for a in self._audio_buffer if a.timestamp >= cutoff]

            start_time = video_frames[0].timestamp if video_frames else cutoff
            end_time = now

        return {
            "video_frames": video_frames,
            "audio_chunks": audio_chunks,
            "start_time": start_time,
            "end_time": end_time,
        }

    def extend_buffer(self, extra_seconds: float = 5.0):
        """
        触发后延长缓存时间，用于采集触发后额外的数据。
        这样总缓存 = 触发前 duration 秒 + 触发后 extra_seconds 秒。
        """
        if not self._triggered or not self._trigger_time:
            return

        # 暂时扩大缓存时长
        self.video_duration = extra_seconds
        self.audio_duration = extra_seconds

    def collect_full_clip(self) -> Optional[dict]:
        """
        触发延长结束后，收集完整的 10 秒片段（触发前 5s + 触发后 5s）。

        Returns:
            dict or None（未就绪时返回 None）: {
                "video_frames": list[FrameData],
                "audio_chunks": list[AudioData],
                "start_time": float,
                "end_time": float,
                "trigger_time": float,
            }
        """
        if not self._triggered or not self._trigger_time:
            return None

        now = time.time()
        trigger_time = self._trigger_time

        with self._lock:
            # 触发前 5 秒 → 触发后 extra_seconds 秒
            cutoff = trigger_time - 5.0

            video_frames = [f for f in self._video_buffer if f.timestamp >= cutoff]
            audio_chunks = [a for a in self._audio_buffer if a.timestamp >= cutoff]

            if not video_frames:
                return None

            start_time = video_frames[0].timestamp

        return {
            "video_frames": video_frames,
            "audio_chunks": audio_chunks,
            "start_time": start_time,
            "end_time": now,
            "trigger_time": trigger_time,
        }

    def clear_trigger(self):
        """清除触发状态"""
        self._triggered = False
        self._trigger_time = None
        # 恢复默认缓存时长
        self.video_duration = 5.0
        self.audio_duration = 5.0

    # ── 清空 ──────────────────────────────────────────────────

    def clear(self):
        """清空所有缓存"""
        with self._lock:
            self._video_buffer.clear()
            self._audio_buffer.clear()
            self._triggered = False
            self._trigger_time = None

    # ── 统计 ──────────────────────────────────────────────────

    @property
    def video_count(self) -> int:
        return len(self._video_buffer)

    @property
    def audio_count(self) -> int:
        return len(self._audio_buffer)

    @property
    def video_duration_actual(self) -> float:
        """实际缓存视频时长（秒）"""
        if not self._video_buffer:
            return 0.0
        return self._video_buffer[-1].timestamp - self._video_buffer[0].timestamp

    def stats(self) -> dict:
        """缓存状态统计"""
        return {
            "video_frames": self.video_count,
            "audio_chunks": self.audio_count,
            "video_duration_actual": round(self.video_duration_actual, 2),
            "triggered": self._triggered,
        }


# =====================================================================
#  工具函数：将缓存数据导出为视频 + 音频文件
# =====================================================================

_CLIP_OUTPUT_DIR: str = os.path.join(
    os.path.dirname(__file__), "clips"
)


def _ensure_clip_dir():
    """确保导出目录存在"""
    os.makedirs(_CLIP_OUTPUT_DIR, exist_ok=True)


def save_clip_to_files(clip_data: dict, sample_rate: int = 16000) -> dict:
    """
    将缓存数据导出为带音轨的视频 (.mp4) 文件。

    流程:
      1. 用 OpenCV 将视频帧导出为临时无声 .mp4
      2. 将音频块导出为临时 .wav
      3. 用 ffmpeg 将音视频混流为带音轨的最终 .mp4
      4. 清理临时文件（ffmpeg 失败时回退为无声视频）

    Args:
        clip_data: collect_full_clip() 返回的数据
        sample_rate: 音频采样率

    Returns:
        dict: {
            "video_path": str,   # 最终视频文件路径（带音轨或无声回退）
            "audio_path": str,   # 音频文件路径（混流后可能已被删除）
            "clip_id": str,      # 唯一标识
            "duration_sec": float,
            "fps": float,
        }
    """
    _ensure_clip_dir()
    clip_id = f"clip_{uuid.uuid4().hex[:12]}"
    final_video = os.path.join(_CLIP_OUTPUT_DIR, f"{clip_id}.mp4")   # 最终产物
    temp_video = os.path.join(_CLIP_OUTPUT_DIR, f"_{clip_id}_tmp.mp4")  # 临时无声视频
    temp_audio = os.path.join(_CLIP_OUTPUT_DIR, f"{clip_id}.wav")       # 临时音频

    video_frames = clip_data.get("video_frames", [])
    audio_chunks = clip_data.get("audio_chunks", [])

    # ── 1. 导出临时无声视频 ──────────────────────────────────
    if video_frames:
        h, w = video_frames[0].image.shape[:2]
        fps = _estimate_fps(video_frames)
        FOURCC_H264 = cv2.VideoWriter_fourcc(*"avc1")
        FOURCC_MP4V = cv2.VideoWriter_fourcc(*"mp4v")
        fourcc = FOURCC_H264 if _is_codec_available(FOURCC_H264) else FOURCC_MP4V
        writer = cv2.VideoWriter(temp_video, fourcc, fps, (w, h))
        for f in video_frames:
            writer.write(f.image)
        writer.release()
    else:
        _create_placeholder_video(temp_video, duration_sec=3.0)
        fps = 0.0

    # ── 2. 导出临时音频 ──────────────────────────────────────
    if audio_chunks:
        _save_audio_wav(temp_audio, audio_chunks, sample_rate)
    else:
        _create_silent_audio(temp_audio, duration_sec=3.0, sample_rate=sample_rate)

    # ── 3. ffmpeg 混流：将音频嵌入视频 ───────────────────────
    try:
        cmd = [
            FFMPEG_PATH,
            "-i", temp_video,       # 视频输入（无声）
            "-i", temp_audio,       # 音频输入
            "-c:v", "copy",         # 视频不重新编码，保持画质与速度
            "-c:a", "aac",          # 音频编码为 AAC（MP4 标准）
            "-map", "0:v:0",        # 取第一个输入的视频流
            "-map", "1:a:0",        # 取第二个输入的音频流
            "-shortest",            # 以较短的流为准，保证音视频对齐
            "-y",                   # 覆盖已存在文件
            final_video,
        ]
        subprocess.run(cmd, check=True, capture_output=True, timeout=30)

        # 混流成功 → 删除临时文件
        for f in (temp_video, temp_audio):
            try:
                os.remove(f)
            except OSError:
                pass

        mux_ok = True
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"[WARN] ffmpeg 混流失败，回退使用无声视频: {e}")
        # 混流失败 → 回退：将临时视频作为最终结果
        os.replace(temp_video, final_video)
        # 保留音频文件以便调试
        mux_ok = False

    # ── 4. 计算实际时长 ──────────────────────────────────────
    start_time = clip_data.get("start_time", 0.0)
    end_time = clip_data.get("end_time", time.time())
    duration_sec = round(end_time - start_time, 2)

    return {
        "video_path": final_video,
        "audio_path": temp_audio if os.path.exists(temp_audio) else "",
        "clip_id": clip_id,
        "duration_sec": duration_sec,
        "fps": round(fps, 1),
    }


def _is_codec_available(fourcc) -> bool:
    """检查指定的 fourcc 编码器在当前 OpenCV 构建中是否可用"""
    try:
        test_path = os.path.join(_CLIP_OUTPUT_DIR, "_codec_test_.mp4")
        writer = cv2.VideoWriter(test_path, fourcc, 10.0, (64, 64))
        ok = writer.isOpened()
        writer.release()
        if os.path.exists(test_path):
            os.remove(test_path)
        return ok
    except Exception:
        return False


def _estimate_fps(video_frames: list) -> float:
    """估算实际帧率"""
    if len(video_frames) < 2:
        return 10.0
    timestamps = [f.timestamp for f in video_frames]
    duration = timestamps[-1] - timestamps[0]
    if duration <= 0:
        return 10.0
    return len(video_frames) / duration


def _save_audio_wav(path: str, chunks: list[AudioData], sample_rate: int):
    """将音频块列表写入 WAV 文件"""
    all_samples = np.concatenate([c.samples for c in chunks])
    # 确保为 int16
    if all_samples.dtype != np.int16:
        max_val = np.max(np.abs(all_samples))
        if max_val > 0:
            all_samples = (all_samples / max_val * 32767).astype(np.int16)
        else:
            all_samples = np.zeros_like(all_samples, dtype=np.int16)

    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)           # 单声道
        wf.setsampwidth(2)           # 16-bit = 2 bytes
        wf.setframerate(sample_rate)
        wf.writeframes(all_samples.tobytes())


def _create_placeholder_video(path: str, duration_sec: float = 3.0, fps: float = 10.0):
    """创建空白占位视频（无帧数据时回退使用）"""
    h, w = 480, 640
    FOURCC_H264 = cv2.VideoWriter_fourcc(*"avc1")
    FOURCC_MP4V = cv2.VideoWriter_fourcc(*"mp4v")
    fourcc = FOURCC_H264 if _is_codec_available(FOURCC_H264) else FOURCC_MP4V
    writer = cv2.VideoWriter(path, fourcc, fps, (w, h))
    total_frames = int(duration_sec * fps)
    for _ in range(total_frames):
        blank = np.zeros((h, w, 3), dtype=np.uint8)
        # 添加提示文字
        cv2.putText(blank, "No video data", (w // 4, h // 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        writer.write(blank)
    writer.release()


def _create_silent_audio(path: str, duration_sec: float = 3.0, sample_rate: int = 16000):
    """创建静音音频占位（无音频数据时回退使用）"""
    num_samples = int(duration_sec * sample_rate)
    silent = np.zeros(num_samples, dtype=np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(silent.tobytes())
