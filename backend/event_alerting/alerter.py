"""
暖守 · 分级报警模块
===================
根据精判结果的 urgency 等级执行不同级别的报警动作:
  - low:     写入日志文件（任务1）
  - medium:  钉钉/企业微信 WebHook 推送（任务2）
  - high:    电话/短信接口预留（任务3）

Usage:
    from alerter import Alerter
    alerter = Alerter()
    result = alerter.alert(level="medium", message="检测到跌倒事件")
"""

import json
import logging
import os
import time
from typing import Optional

# ── 日志配置 ─────────────────────────────────────────────────────────
logger = logging.getLogger("warmwatch.alerter")

# ── 环境变量配置（推荐通过 .env 或系统环境变量注入）───────────────────
DINGTALK_WEBHOOK = os.getenv("DINGTALK_WEBHOOK", "")
WECHAT_WEBHOOK = os.getenv("WECHAT_WEBHOOK", "")
PHONE_NUMBER = os.getenv("ALERT_PHONE", "")
SMS_API_KEY = os.getenv("SMS_API_KEY", "")


class Alerter:
    """
    分级报警器，根据精判结果的 level 执行对应动作。

    Args:
        dingtalk_webhook: 钉钉机器人 WebHook URL
        wechat_webhook:   企业微信机器人 WebHook URL
        phone_number:     预留-电话号码
        sms_api_key:      预留-短信服务 API Key
        log_dir:          报警日志目录
    """

    def __init__(
        self,
        dingtalk_webhook: str = DINGTALK_WEBHOOK,
        wechat_webhook: str = WECHAT_WEBHOOK,
        phone_number: str = PHONE_NUMBER,
        sms_api_key: str = SMS_API_KEY,
        log_dir: str = "logs/alerts",
    ):
        self.dingtalk_webhook = dingtalk_webhook
        self.wechat_webhook = wechat_webhook
        self.phone_number = phone_number
        self.sms_api_key = sms_api_key
        self.log_dir = log_dir
        os.makedirs(log_dir, exist_ok=True)

    # ── 统一报警入口 ──────────────────────────────────────────────

    def alert(
        self,
        level: str,
        message: str,
        event_id: str = "",
        confidence: float = 0.0,
        description: str = "",
        video_path: str = "",
        audio_text: str = "无",
    ) -> dict:
        """
        执行分级报警。

        Args:
            level:       报警级别 "low" | "medium" | "high"
            message:     报警消息
            event_id:    事件 ID（可选）
            confidence:  置信度 [0, 1]
            description: 事件描述
            video_path:  关联视频路径
            audio_text:  音频语音识别文字，默认为 "无"

        Returns:
            dict: 报警结果
                  {
                      "level": str,
                      "action": str,       # "log" | "webhook" | "reserved"
                      "success": bool,
                      "detail": any,
                  }
        """
        level = level.lower()
        if level not in ("low", "medium", "high"):
            level = "low"

        if level == "low":
            return self._alert_low(message, event_id, confidence, description, audio_text)
        elif level == "medium":
            return self._alert_medium(
                message, event_id, confidence, description, video_path, audio_text
            )
        else:  # high
            return self._alert_high(
                message, event_id, confidence, description, video_path, audio_text
            )

    # ── 任务1: 低级别报警 → 写入日志 ─────────────────────────────

    def _alert_low(
        self,
        message: str,
        event_id: str,
        confidence: float,
        description: str,
        audio_text: str = "无",
    ) -> dict:
        """
        低级别报警：将结构化报警写入日志文件 + Python logging。

        每条日志为 JSON 行格式，便于后续日志采集与分析。
        """
        log_entry = {
            "timestamp": time.time(),
            "time_str": time.strftime("%Y-%m-%d %H:%M:%S"),
            "level": "low",
            "event_id": event_id,
            "message": message,
            "confidence": round(confidence, 4),
            "description": description,
            "audio_text": audio_text,
        }

        # 按日期分片写入 JSON Lines 文件
        log_file = os.path.join(
            self.log_dir, f"alert_low_{time.strftime('%Y%m%d')}.log"
        )
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")

        # 同步输出到 Python logging
        logger.info(
            "[LOW] %s | event_id=%s | confidence=%.3f",
            message, event_id, confidence,
        )

        return {
            "level": "low",
            "action": "log",
            "success": True,
            "detail": "报警已写入日志文件",
        }

    # ── 任务2: 中级别报警 → 钉钉 + 企业微信 WebHook ────────────

    def _alert_medium(
        self,
        message: str,
        event_id: str,
        confidence: float,
        description: str,
        video_path: str,
        audio_text: str = "无",
    ) -> dict:
        """
        中级别报警：同时向钉钉和企业微信机器人推送 Markdown 消息。
        
        任一通道成功即视为整体成功。
        """
        results = []

        if self.dingtalk_webhook:
            ok = self._push_dingtalk(
                message, event_id, confidence, description
            )
            results.append({"channel": "dingtalk", "success": ok})

        if self.wechat_webhook:
            ok = self._push_wechat(
                message, event_id, confidence, description
            )
            results.append({"channel": "wechat", "success": ok})

        success = any(r["success"] for r in results) if results else False

        return {
            "level": "medium",
            "action": "webhook",
            "success": success,
            "detail": results,
        }

    # ── 任务3: 高级别报警 → 电话/短信接口预留 ─────────────────

    def _alert_high(
        self,
        message: str,
        event_id: str,
        confidence: float,
        description: str,
        video_path: str,
        audio_text: str = "无",
    ) -> dict:
        """
        高级别报警：写入独立日志文件 + 预留电话/短信接口。

        TODO: 集成第三方 SMS 或语音呼叫服务
              代码示例:
                  if self.phone_number and self.sms_api_key:
                      send_sms(self.phone_number, message)
                      send_voice_call(self.phone_number, message)
        """
        # 始终写入高优日志（独立文件存放，方便监控告警系统消费）
        log_entry = {
            "timestamp": time.time(),
            "time_str": time.strftime("%Y-%m-%d %H:%M:%S"),
            "level": "high",
            "event_id": event_id,
            "message": message,
            "confidence": round(confidence, 4),
            "description": description,
            "video_path": video_path,
            "audio_text": audio_text,
        }
        log_file = os.path.join(
            self.log_dir, f"alert_high_{time.strftime('%Y%m%d')}.log"
        )
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")

        logger.warning(
            "[HIGH] %s | event_id=%s | confidence=%.3f",
            message, event_id, confidence,
        )

        # ── 预留: 电话/短信调用点 ──
        # if self.phone_number and self.sms_api_key:
        #     _send_sms(self.phone_number, message)
        #     _send_voice_call(self.phone_number, message)

        return {
            "level": "high",
            "action": "reserved",
            "success": True,
            "detail": "高级报警已记录日志（电话/短信接口预留，待集成）",
        }

    # ════════════════════════════════════════════════════════════════
    #  WebHook 推送实现
    # ════════════════════════════════════════════════════════════════

    def _push_dingtalk(
        self,
        message: str,
        event_id: str,
        confidence: float,
        description: str,
    ) -> bool:
        """
        推送钉钉自定义机器人 Markdown 消息。

        文档: https://open.dingtalk.com/document/robots/custom-robot-access
        """
        import httpx

        try:
            payload = {
                "msgtype": "markdown",
                "markdown": {
                    "title": "⚠️ 暖守跌倒报警",
                    "text": (
                        f"### ⚠️ 跌倒报警通知\n\n"
                        f"- **事件 ID**: {event_id or 'N/A'}\n"
                        f"- **消息**: {message}\n"
                        f"- **置信度**: {confidence:.1%}\n"
                        f"- **描述**: {description or '无'}\n"
                        f"- **时间**: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                    ),
                },
            }
            resp = httpx.post(
                self.dingtalk_webhook, json=payload, timeout=10
            )
            resp.raise_for_status()
            result = resp.json()
            if result.get("errcode") != 0:
                logger.error("钉钉推送失败: %s", result)
                return False
            logger.info("钉钉推送成功 | event_id=%s", event_id)
            return True
        except Exception as e:
            logger.error("钉钉推送异常: %s", e)
            return False

    def _push_wechat(
        self,
        message: str,
        event_id: str,
        confidence: float,
        description: str,
    ) -> bool:
        """
        推送企业微信机器人 Markdown 消息。

        文档: https://developer.work.weixin.qq.com/document/path/91770
        """
        import httpx

        try:
            payload = {
                "msgtype": "markdown",
                "markdown": {
                    "content": (
                        f"**⚠️ 跌倒报警通知**\n"
                        f"> 事件 ID: {event_id or 'N/A'}\n"
                        f"> 消息: {message}\n"
                        f"> 置信度: {confidence:.1%}\n"
                        f"> 描述: {description or '无'}\n"
                        f"> 时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                    ),
                },
            }
            resp = httpx.post(
                self.wechat_webhook, json=payload, timeout=10
            )
            resp.raise_for_status()
            logger.info("企业微信推送成功 | event_id=%s", event_id)
            return True
        except Exception as e:
            logger.error("企业微信推送异常: %s", e)
            return False
