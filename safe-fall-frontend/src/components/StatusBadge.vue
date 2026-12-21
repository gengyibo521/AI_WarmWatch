<template>
  <span class="status-badge" :class="`status-badge--${state}`">
    <span class="status-badge__dot" />
    <span class="status-badge__label">{{ label }}</span>
  </span>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  state: {
    type: String,
    default: 'normal',
    validator: (v) => ['normal', 'suspicious', 'fallen'].includes(v),
  },
  confidence: {
    type: Number,
    default: 0.0,
  },
})

const labels = {
  normal: '正常',
  suspicious: '可疑',
  fallen: '已跌倒',
}

const label = computed(() => labels[props.state] ?? '未知')
</script>

<style scoped>
.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border-radius: 12px;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  transition: all 0.3s ease;
}

.status-badge__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  animation: pulse 1.5s ease-in-out infinite;
}

/* ── 正常 ── */
.status-badge--normal {
  background: #e8f5e9;
  color: #2e7d32;
}
.status-badge--normal .status-badge__dot {
  background: #4caf50;
}

/* ── 可疑 ── */
.status-badge--suspicious {
  background: #fff8e1;
  color: #e65100;
}
.status-badge--suspicious .status-badge__dot {
  background: #ff9800;
  animation-duration: 0.8s;
}

/* ── 已跌倒 ── */
.status-badge--fallen {
  background: #ffebee;
  color: #c62828;
}
.status-badge--fallen .status-badge__dot {
  background: #f44336;
  animation-duration: 0.5s;
}

@keyframes pulse {
  0%, 100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.6;
    transform: scale(1.2);
  }
}
</style>
