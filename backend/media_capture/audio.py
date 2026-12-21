"""
暖守 · 麦克风采集模块 (PyAudio)
===========================
实现麦克风音频流采集，支持配置采样率、块大小、声道数。
"""

import threading
import time
from typing import Optional, Callable

import numpy as np

try:
    import pyaudio
except ImportError:
    pyaudio = None


class AudioCapture:
    """PyAudio 麦克风采集器"""

    def __init__(
        self,
        device_index: Optional[int] = None,
        sample_rate: int = 16000,
        chunk_size: int = 1024,
        channels: int = 1,
        format=pyaudio.paInt16 if pyaudio else 8,  # paInt16 = 8
    ):
        self.device_index = device_index
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size
        self.channels = channels
        self.format = format
        self._audio = pyaudio.PyAudio() if pyaudio else None
        self._stream: Optional = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._callback: Optional[Callable[[np.ndarray], None]] = None
        self._chunks: list[np.ndarray] = []

    # ── 生命周期 ──────────────────────────────────────────────

    def start(self, callback: Optional[Callable[[np.ndarray], None]] = None):
        """启动音频采集"""
        if self._audio is None:
            raise RuntimeError("PyAudio 未安装，请先 pip install pyaudio")
        if self._running:
            return

        self._callback = callback
        self._stream = self._audio.open(
            format=self.format,
            channels=self.channels,
            rate=self.sample_rate,
            input=True,
            input_device_index=self.device_index,
            frames_per_buffer=self.chunk_size,
            stream_callback=self._stream_callback,
        )
        self._stream.start_stream()
        self._running = True

    def stop(self):
        """停止音频采集"""
        self._running = False
        if self._stream:
            self._stream.stop_stream()
            self._stream.close()
            self._stream = None
        if self._audio:
            self._audio.terminate()
            self._audio = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()

    # ── 回调 ──────────────────────────────────────────────────

    def _stream_callback(self, in_data, frame_count, time_info, status):
        """PyAudio 流回调"""
        audio_array = np.frombuffer(in_data, dtype=np.int16).astype(np.float32)
        audio_array /= 32768.0  # 归一化到 [-1, 1]

        with threading.Lock():
            self._chunks.append(audio_array)

        if self._callback:
            self._callback(audio_array)

        return (None, pyaudio.paContinue)

    # ── 读取 ──────────────────────────────────────────────────

    def read_chunk(self) -> Optional[np.ndarray]:
        """读取并清空最近的音频块"""
        with threading.Lock():
            if not self._chunks:
                return None
            chunk = np.concatenate(self._chunks)
            self._chunks.clear()
        return chunk

    # ── 属性 ──────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        return self._running

    # ── 工具 ──────────────────────────────────────────────────

    @staticmethod
    def list_devices():
        """列出所有音频输入设备"""
        if pyaudio is None:
            return []
        audio = pyaudio.PyAudio()
        devices = []
        for i in range(audio.get_device_count()):
            info = audio.get_device_info_by_index(i)
            if info["maxInputChannels"] > 0:
                devices.append({
                    "index": i,
                    "name": info["name"],
                    "channels": info["maxInputChannels"],
                    "sample_rate": int(info["defaultSampleRate"]),
                })
        audio.terminate()
        return devices
