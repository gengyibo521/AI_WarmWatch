"""
暖守 · Qwen 大模型精判客户端
===========================
封装 Qwen3.5-Omni API 调用，上传 10 秒音视频片段获取精判结果。

API 文档参考:
  https://bailian.console.aliyun.com/cn-beijing/?spm=5176.29597918.J_F4r-7Zs_PtjrjEY48APSA.d_primary.4b34133cekrbgB&tab=doc#/doc/?type=model&url=2845871

调用参数:
  - 模型: qwen3.5-omni
  - 输入: 10 秒视频文件 + 同步音频
  - 输出: {"is_fall": bool, "confidence": float, "urgency": "low|medium|high", "description": str}
"""

import json
import os
import time
from dataclasses import dataclass, asdict
from typing import Optional

import httpx

# ── 配置 ───────────────────────────────────────────────────────────
# 注意：如果使用阿里云国内站，请用 dashscope.aliyuncs.com；
#       如果使用国际站，请用 dashscope-intl.aliyuncs.com

QWEN_API_KEY = os.environ.get("DASHSCOPE_API_KEY", "")
QWEN_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
QWEN_MODEL = "qwen-omni-turbo"

# 超时设置
TIMEOUT_SEC = 120


# ── 输出数据模型 ──────────────────────────────────────────────────

@dataclass
class QwenJudgement:
    """
    Qwen API 精判结果数据模型。

    Attributes:
        is_fall:      是否跌倒
        confidence:   置信度 [0, 1]
        urgency:      紧急等级 "low" | "medium" | "high"
        description:  文本描述
        audio_text:   音频中的语音文字（识别结果），无语音或安静环境时为 "无"
        raw_response: 原始 API 返回（调试用）
        elapsed_sec:  API 调用耗时（秒）
    """
    is_fall: bool
    confidence: float
    urgency: str          # "low" | "medium" | "high"
    description: str
    audio_text: str = "无"
    raw_response: Optional[dict] = None
    elapsed_sec: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def urgency_level(self) -> int:
        """紧急等级转数值（便于比较）"""
        return {"low": 0, "medium": 1, "high": 2}.get(self.urgency, 0)

    @property
    def is_actionable(self) -> bool:
        """是否可执行（非跌倒或低紧急不重复触发）"""
        return self.is_fall and self.urgency_level >= 1


# ── 异常 ──────────────────────────────────────────────────────────

class QwenAPIError(Exception):
    """Qwen API 调用异常"""
    pass


class QwenAuthError(QwenAPIError):
    """认证失败（API Key 无效）"""
    pass


class QwenRateLimitError(QwenAPIError):
    """频率限制"""
    pass


# ── 客户端 ────────────────────────────────────────────────────────

class QwenClient:
    """
    Qwen3.5-Omni API 客户端。

    负责:
      1. 上传音视频文件
      2. 调用多模态推理
      3. 解析精判结果

    Usage:
        client = QwenClient(api_key="sk-xxx")
        result = client.judge("path/to/video.mp4", "path/to/audio.wav")
        print(result.to_dict())
    """

    def __init__(
        self,
        api_key: str = "",
        base_url: str = QWEN_BASE_URL,
        model: str = QWEN_MODEL,
        timeout_sec: int = TIMEOUT_SEC,
    ):
        self.api_key = api_key or QWEN_API_KEY
        if not self.api_key:
            raise QwenAuthError("QWEN_API_KEY 未设置。请通过环境变量或参数提供。")

        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_sec = timeout_sec

        # HTTP 客户端
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_sec),
            headers={
                "Authorization": f"Bearer {self.api_key}",
            },
        )

    # ── 精判主入口 ──────────────────────────────────────────────

    def judge(
        self,
        video_path: str,
        audio_path: str = "",
    ) -> QwenJudgement:
        """
        对视频片段进行 Qwen 多模态精判（视频自带音轨，无需单独传音频）。

        Args:
            video_path: 视频文件路径（.mp4，含音轨）
            audio_path: 已废弃，保留参数兼容性

        Returns:
            QwenJudgement: 精判结果
        """
        if not os.path.exists(video_path):
            raise FileNotFoundError(f"视频文件不存在: {video_path}")

        start_time = time.time()

        try:
            result = self._call_qwen(video_path)
        except Exception as e:
            raise QwenAPIError(f"Qwen API 调用失败: {e}") from e

        elapsed = time.time() - start_time

        # 解析结果
        judgement = self._parse_response(result, elapsed)
        return judgement

    # ── API 调用 ────────────────────────────────────────────────

    def _call_qwen(self, video_path: str) -> dict:
        """
        调用 qwen-omni-turbo 多模态推理接口。

        参考官方文档:
          https://help.aliyun.com/zh/model-studio/developer-reference/use-qwen-omni-turbo-to-process-video
          POST /compatible-mode/v1/chat/completions

        注意: qwen-omni-turbo 支持的内容类型为:
          text / image_url / video_url / video
          视频文件自带音轨，无需额外传入 audio_url。
        """
        url = f"{self.base_url}/chat/completions"

        # 读取视频文件并 base64 编码
        import base64 as b64

        with open(video_path, "rb") as f:
            video_b64 = b64.b64encode(f.read()).decode("utf-8")

        # 构造请求体
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是一名跌倒检测专家。请分析提供的视频（包含画面和声音），"
                        "判断是否发生跌倒事件。"
                        "输出必须是严格的 JSON 格式，包含以下字段：\n"
                        '  - "is_fall": bool, 是否发生跌倒\n'
                        '  - "confidence": float, 置信度 [0, 1]\n'
                        '  - "urgency": str, 紧急等级 "low" | "medium" | "high"\n'
                        '  - "description": str, 对事件的简短描述\n'
                        '  - "audio_text": str, 视频音频中包含的语音文字，'
                        '如果没有人说话或环境安静则输出"无"\n'
                        "不要输出任何其他内容。"
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "video_url",
                            "video_url": {"url": f"data:video/mp4;base64,{video_b64}"},
                        },
                        {
                            "type": "text",
                            "text": "请分析以上视频的画面和声音，判断是否发生跌倒事件，"
                            "并识别音频中的语音内容。",
                        },
                    ],
                },
            ],
        }

        response = self._client.post(url, json=payload)

        # ── 错误处理 ───────────────────────────────────────────
        if response.status_code == 401:
            raise QwenAuthError(
                f"API 认证失败 (HTTP 401)。请检查 API Key。"
            )
        elif response.status_code == 429:
            raise QwenRateLimitError(
                f"API 频率限制 (HTTP 429)。请稍后重试。"
            )
        elif response.status_code != 200:
            raise QwenAPIError(
                f"API 返回异常 (HTTP {response.status_code}): {response.text}"
            )

        result = response.json()

        # 检查 API 返回中的错误
        if "error" in result:
            raise QwenAPIError(f"API 返回错误: {result['error']}")

        return result

    # ── 结果解析 ────────────────────────────────────────────────

    def _parse_response(self, response: dict, elapsed_sec: float) -> QwenJudgement:
        """
        从 API 返回中解析精判结果。

        API 返回结构参考:
        {
            "choices": [
                {
                    "message": {
                        "content": '{"is_fall": true, "confidence": 0.92, ...}'
                    }
                }
            ]
        }
        """
        try:
            choices = response.get("choices", [])
            if not choices:
                raise ValueError("API 返回中无 choices 字段")

            content = choices[0].get("message", {}).get("content", "")
            if not content:
                raise ValueError("API 返回中无 content 字段")

            # 尝试解析 JSON（模型可能返回 markdown 包裹的 JSON）
            parsed = self._extract_json(content)

            is_fall = bool(parsed.get("is_fall", False))
            confidence = float(parsed.get("confidence", 0.0))
            urgency = str(parsed.get("urgency", "low")).lower()
            description = str(parsed.get("description", ""))
            audio_text = str(parsed.get("audio_text", "无")).strip()
            if not audio_text:
                audio_text = "无"

            # 校验 urgency 合法性
            if urgency not in ("low", "medium", "high"):
                urgency = "low"

            # 裁剪置信度范围
            confidence = max(0.0, min(1.0, confidence))

            return QwenJudgement(
                is_fall=is_fall,
                confidence=confidence,
                urgency=urgency,
                description=description,
                audio_text=audio_text,
                raw_response=response,
                elapsed_sec=round(elapsed_sec, 2),
            )

        except Exception as e:
            # 若解析失败，返回一个"解析失败"的默认结果
            return QwenJudgement(
                is_fall=False,
                confidence=0.0,
                urgency="low",
                description=f"精判结果解析失败: {e}",
                audio_text="无",
                raw_response=response,
                elapsed_sec=round(elapsed_sec, 2),
            )

    # ── JSON 提取 ──────────────────────────────────────────────

    @staticmethod
    def _extract_json(text: str) -> dict:
        """
        从文本中提取 JSON 对象。
        处理模型可能返回 markdown 代码块包裹的情况。
        """
        text = text.strip()

        # 尝试直接解析
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # 尝试从 ```json ... ``` 代码块中提取
        import re
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1).strip())
            except json.JSONDecodeError:
                pass

        # 尝试从最外层的 {} 中提取
        brace_start = text.find("{")
        brace_end = text.rfind("}")
        if brace_start != -1 and brace_end > brace_start:
            try:
                return json.loads(text[brace_start : brace_end + 1])
            except json.JSONDecodeError:
                pass

        raise ValueError(f"无法从响应中提取 JSON: {text[:200]}")

    # ── 资源管理 ────────────────────────────────────────────────

    def close(self):
        """关闭 HTTP 客户端"""
        if self._client:
            self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
