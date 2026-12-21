"""
暖守 · 精判事件管理器
=====================
管理 Qwen 精判结果的缓存与防重复触发逻辑。

核心功能:
  1. 缓存最近 N 条精判结果
  2. 防重复触发：同一事件在冷却期内不会重复调用 Qwen API
  3. 事件去重：基于时间窗口判断是否为同一事件
"""

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from ai_judgment.qwen_client import QwenJudgement


@dataclass
class FallEvent:
    """
    跌倒事件记录。

    Attributes:
        event_id:       事件唯一标识
        trigger_time:   初筛触发时间（时间戳）
        judgement:      Qwen 精判结果
        created_at:     记录创建时间
        acknowledged:   是否已被确认
    """
    event_id: str
    trigger_time: float
    judgement: QwenJudgement
    created_at: float = field(default_factory=time.time)
    acknowledged: bool = False

    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "trigger_time": self.trigger_time,
            "judgement": self.judgement.to_dict(),
            "created_at": self.created_at,
            "acknowledged": self.acknowledged,
        }


class EventManager:
    """
    精判事件管理器。

    负责:
      - 缓存历史事件
      - 防重复触发（冷却期检查）
      - 事件查询与清理

    Args:
        cooldown_sec:   同一事件的冷却时间（秒），默认 30 秒
        max_events:     最多缓存的事件数
        event_window:   判断是否为同一事件的时间窗口（秒），默认 10 秒
    """

    def __init__(
        self,
        cooldown_sec: float = 30.0,
        max_events: int = 100,
        event_window: float = 10.0,
    ):
        self.cooldown_sec = cooldown_sec
        self.event_window = event_window
        self._events: deque[FallEvent] = deque(maxlen=max_events)
        self._last_judgement_time: float = 0.0  # 上次精判调用时间
        self._last_event_id: str = ""            # 上次事件 ID

    # ── 防重复检查 ──────────────────────────────────────────────

    def should_skip_judge(self, trigger_time: float) -> bool:
        """
        判断是否应跳过本次精判调用（防重复触发）。

        满足以下任一条件时跳过:
          1. 距离上次精判调用 < cooldown_sec
          2. 距离最近事件 < event_window（可能为同一事件）

        Args:
            trigger_time: 本次初筛触发的时间戳

        Returns:
            True=应跳过（不调用 API）, False=可以调用
        """
        now = time.time()

        # 条件 1: 冷却期检查
        if now - self._last_judgement_time < self.cooldown_sec:
            return True

        # 条件 2: 同一事件窗口检查
        if self._events:
            latest = self._events[-1]
            if abs(trigger_time - latest.trigger_time) < self.event_window:
                return True

        return False

    # ── 记录事件 ────────────────────────────────────────────────

    def record_judgement(
        self,
        event_id: str,
        trigger_time: float,
        judgement: QwenJudgement,
    ) -> FallEvent:
        """
        记录一次精判结果。

        Args:
            event_id:     事件 ID
            trigger_time: 初筛触发时间
            judgement:    Qwen 精判结果

        Returns:
            FallEvent: 创建的事件记录
        """
        event = FallEvent(
            event_id=event_id,
            trigger_time=trigger_time,
            judgement=judgement,
        )
        self._events.append(event)
        self._last_judgement_time = time.time()
        self._last_event_id = event_id
        return event

    # ── 事件查询 ────────────────────────────────────────────────

    def get_latest_event(self) -> Optional[FallEvent]:
        """获取最近一次事件"""
        if not self._events:
            return None
        return self._events[-1]

    def get_event_by_id(self, event_id: str) -> Optional[FallEvent]:
        """根据事件 ID 查询"""
        for event in self._events:
            if event.event_id == event_id:
                return event
        return None

    def get_recent_events(
        self,
        limit: int = 10,
        since: Optional[float] = None,
    ) -> list[FallEvent]:
        """
        获取最近的事件列表。

        Args:
            limit: 最多返回条数
            since: 可选，只返回该时间戳之后的事件

        Returns:
            事件列表（按时间倒序）
        """
        result = list(self._events)
        if since is not None:
            result = [e for e in result if e.created_at >= since]
        return list(reversed(result))[:limit]

    def get_all_events(self) -> list[dict]:
        """获取所有事件（字典列表，用于 API 返回）"""
        return [e.to_dict() for e in self._events]

    # ── 事件确认 ────────────────────────────────────────────────

    def acknowledge_event(self, event_id: str) -> bool:
        """
        确认事件（标记已处理）。

        Returns:
            True=确认成功, False=事件不存在
        """
        event = self.get_event_by_id(event_id)
        if event is None:
            return False
        event.acknowledged = True
        return True

    # ── 清理 ────────────────────────────────────────────────────

    def clean_old_events(self, max_age_sec: float = 3600):
        """
        清理过期事件。

        Args:
            max_age_sec: 最大保留时长（秒），默认 1 小时
        """
        cutoff = time.time() - max_age_sec
        # deque 不支持中间删除，重建
        self._events = deque(
            [e for e in self._events if e.created_at >= cutoff],
            maxlen=self._events.maxlen,
        )

    def reset(self):
        """重置所有状态"""
        self._events.clear()
        self._last_judgement_time = 0.0
        self._last_event_id = ""

    # ── 统计 ────────────────────────────────────────────────────

    @property
    def total_events(self) -> int:
        return len(self._events)

    def stats(self) -> dict:
        """事件管理器状态统计"""
        return {
            "total_events": self.total_events,
            "last_judgement_time": self._last_judgement_time,
            "cooldown_remaining": max(
                0.0, self.cooldown_sec - (time.time() - self._last_judgement_time)
            ),
            "last_event_id": self._last_event_id,
        }
