<template>
  <div class="sys-status">
    <h3 class="sys-status__title">📊 系统状态监控</h3>

    <!-- 第一行：服务概览卡片 -->
    <div class="sys-status__overview">
      <el-card class="sys-status__overview-card" shadow="hover">
        <div class="sys-status__overview-item">
          <div class="sys-status__label">服务状态</div>
          <el-tag :type="serviceOnline ? 'success' : 'danger'" size="large" effect="dark">
            {{ serviceOnline ? '运行中' : '离线' }}
          </el-tag>
        </div>
      </el-card>
      <el-card class="sys-status__overview-card" shadow="hover">
        <div class="sys-status__overview-item">
          <div class="sys-status__label">摄像头</div>
          <el-tag :type="status.camera ? 'success' : 'danger'" size="large" effect="dark">
            {{ status.camera ? '运行中' : '未启动' }}
          </el-tag>
        </div>
      </el-card>
      <el-card class="sys-status__overview-card" shadow="hover">
        <div class="sys-status__overview-item">
          <div class="sys-status__label">检测状态</div>
          <el-tag
            :type="detectionTagType"
            size="large"
            effect="dark"
          >
            {{ detectionLabel }}
          </el-tag>
        </div>
      </el-card>
      <el-card class="sys-status__overview-card" shadow="hover">
        <div class="sys-status__overview-item">
          <div class="sys-status__label">WebSocket 连接</div>
          <el-tag
            :type="wsConnections > 0 ? 'success' : 'info'"
            size="large"
            effect="dark"
          >
            {{ wsConnections }}
          </el-tag>
        </div>
      </el-card>
    </div>

    <!-- 第二行：详细指标 -->
    <div class="sys-status__details">
      <!-- 硬件资源 -->
      <el-card class="sys-status__detail-card" shadow="hover">
        <template #header>
          <div class="sys-status__card-header">
            <el-icon><Monitor /></el-icon>
            <span>硬件资源</span>
          </div>
        </template>
        <div class="sys-status__metrics">
          <div class="sys-status__metric">
            <div class="sys-status__metric-label">CPU 占用</div>
            <el-progress
              :percentage="status.cpu"
              :status="cpuStatus"
              :stroke-width="16"
              :text-inside="true"
            />
          </div>
          <div class="sys-status__metric">
            <div class="sys-status__metric-label">内存占用</div>
            <el-progress
              :percentage="status.memory"
              :status="memStatus"
              :stroke-width="16"
              :text-inside="true"
            />
          </div>
          <div class="sys-status__metric-info">
            <span>CPU: {{ status.cpu }}%</span>
            <span>内存: {{ status.memory }}%</span>
          </div>
        </div>
        <el-divider />
        <div class="sys-status__uptime">
          <div class="sys-status__uptime-label">系统已运行</div>
          <div class="sys-status__uptime-value">{{ formattedUptime }}</div>
        </div>
      </el-card>

      <!-- 检测详情 -->
      <el-card class="sys-status__detail-card" shadow="hover">
        <template #header>
          <div class="sys-status__card-header">
            <el-icon><DataAnalysis /></el-icon>
            <span>检测详情</span>
          </div>
        </template>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="检测状态">
            <el-tag :type="detectionTagType" size="small">
              {{ detectionLabel }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="综合置信度">
            <span :style="{ color: confidenceColor }">
              {{ (status.confidence * 100).toFixed(1) }}%
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="摄像头">
            <el-tag :type="status.camera ? 'success' : 'danger'" size="small">
              {{ status.camera ? '运行中' : '未启动' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="WebSocket 客户端数">
            {{ wsConnections }}
          </el-descriptions-item>
          <el-descriptions-item label="系统运行">
            <el-tag :type="status.running ? 'success' : 'info'" size="small">
              {{ status.running ? '运行中' : '已停止' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="数据刷新时间">
            {{ lastRefresh }}
          </el-descriptions-item>
        </el-descriptions>
      </el-card>

      <!-- Qwen 精判状态 -->
      <el-card class="sys-status__detail-card" shadow="hover">
        <template #header>
          <div class="sys-status__card-header">
            <el-icon><Cpu /></el-icon>
            <span>Qwen 大模型精判</span>
          </div>
        </template>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="模块状态">
            <el-tag :type="qwenStatus.configured ? 'success' : 'info'" size="small">
              {{ qwenStatus.configured ? '已就绪' : '未配置' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="模型">
            {{ qwenStatus.model || '--' }}
          </el-descriptions-item>
          <el-descriptions-item label="精判事件数">
            <el-tag type="primary" size="small">
              {{ qwenStatus.events?.total_events || 0 }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="冷却剩余">
            {{ qwenStatus.events?.cooldown_remaining?.toFixed(1) || '0.0' }}s
          </el-descriptions-item>
          <el-descriptions-item label="上次精判时间">
            {{ qwenStatus.events?.last_judgement_time ? formatTime(qwenStatus.events.last_judgement_time) : '--' }}
          </el-descriptions-item>
        </el-descriptions>
      </el-card>

      <!-- 快速操作 -->
      <el-card class="sys-status__detail-card" shadow="hover">
        <template #header>
          <div class="sys-status__card-header">
            <el-icon><Operation /></el-icon>
            <span>快速操作</span>
          </div>
        </template>
        <div class="sys-status__actions">
          <el-button
            type="primary"
            :icon="Refresh"
            :loading="refreshing"
            @click="manualRefresh"
          >
            刷新数据
          </el-button>
          <el-button
            :type="status.camera ? 'danger' : 'primary'"
            :loading="togglingCapture"
            @click="toggleCapture"
          >
            {{ status.camera ? '停止采集' : '开始采集' }}
          </el-button>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { Monitor, DataAnalysis, Operation, Refresh, Cpu } from '@element-plus/icons-vue'

const API_BASE = `http://${location.hostname}:8000`

// ── 状态 ──────────────────────────────────────────────────

const status = ref({
  camera: false,
  running: false,
  cpu: 0,
  memory: 0,
  detection: 'idle',
  confidence: 0,
})

// 运行时长（秒）
const uptimeSeconds = ref(0)
const serviceStartTime = ref(0)

// Qwen 精判状态
const qwenStatus = ref({
  configured: false,
  model: null,
  events: {
    total_events: 0,
    last_judgement_time: 0,
    cooldown_remaining: 0,
    last_event_id: '',
  },
})

const wsConnections = ref(0)
const serviceOnline = ref(false)
const refreshing = ref(false)
const togglingCapture = ref(false)
const lastRefresh = ref('--')

// ── 计算属性 ──────────────────────────────────────────────

const detectionLabel = computed(() => {
  const map = { idle: '空闲', monitoring: '监测中', suspicious: '可疑', fallen: '已跌倒' }
  return map[status.value.detection] || status.value.detection
})

const detectionTagType = computed(() => {
  const map = { idle: 'info', monitoring: 'success', suspicious: 'warning', fallen: 'danger' }
  return map[status.value.detection] || 'info'
})

const confidenceColor = computed(() => {
  const c = status.value.confidence
  if (c >= 0.7) return '#f56c6c'
  if (c >= 0.4) return '#e6a23c'
  return '#67c23a'
})

const cpuStatus = computed(() => {
  const v = status.value.cpu
  if (v >= 80) return 'exception'
  if (v >= 50) return 'warning'
  return 'success'
})

const memStatus = computed(() => {
  const v = status.value.memory
  if (v >= 80) return 'exception'
  if (v >= 50) return 'warning'
  return 'success'
})

// 格式化运行时长
const formattedUptime = computed(() => {
  const sec = uptimeSeconds.value
  if (sec <= 0) return '--'
  const d = Math.floor(sec / 86400)
  const h = Math.floor((sec % 86400) / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = sec % 60
  const parts = []
  if (d > 0) parts.push(`${d} 天`)
  if (h > 0) parts.push(`${h} 小时`)
  if (m > 0) parts.push(`${m} 分钟`)
  parts.push(`${s} 秒`)
  return parts.join(' ')
})

// ── 数据获取 ──────────────────────────────────────────────

async function fetchStatus() {
  try {
    const res = await axios.get(`${API_BASE}/api/status`)
    if (res.data && res.data.status === 'ok') {
      status.value = res.data.data || {}
      serviceOnline.value = true
    }
  } catch {
    serviceOnline.value = false
  }

  try {
    const wsRes = await axios.get(`${API_BASE}/api/ws/stats`)
    if (wsRes.data && wsRes.data.status === 'ok') {
      wsConnections.value = wsRes.data.connections || 0
    }
  } catch {
    // ignore
  }

  // 获取系统运行时长
  try {
    const uptimeRes = await axios.get(`${API_BASE}/api/system/uptime`)
    if (uptimeRes.data && uptimeRes.data.status === 'ok') {
      uptimeSeconds.value = uptimeRes.data.uptime_seconds || 0
    }
  } catch {
    // ignore, fallback to local calc
  }

  // 阶段四: 获取 Qwen 精判状态
  try {
    const qRes = await axios.get(`${API_BASE}/api/qwen/status`)
    if (qRes.data && qRes.data.status === 'ok') {
      qwenStatus.value = {
        configured: !!qRes.data.configured,
        model: qRes.data.model || null,
        events: qRes.data.events || {},
      }
    }
  } catch {
    // ignore
  }

  lastRefresh.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
}

async function manualRefresh() {
  refreshing.value = true
  await fetchStatus()
  refreshing.value = false
}

// ── 采集控制 ──────────────────────────────────────────────

async function toggleCapture() {
  togglingCapture.value = true
  try {
    if (status.value.camera) {
      await axios.post(`${API_BASE}/api/capture/stop`)
      ElMessage.success('采集已停止')
    } else {
      await axios.post(`${API_BASE}/api/capture/start`)
      ElMessage.success('采集已启动')
    }
    await fetchStatus()
  } catch (e) {
    ElMessage.error('操作失败: ' + (e.message || '未知错误'))
  } finally {
    togglingCapture.value = false
  }
}

// ── 本地 uptime 兜底 ─────────────────────────────────────

let uptimeTimer = null
// 记录首次获取到 uptime 的时间，后续本地累加

// ── 生命周期 ──────────────────────────────────────────────

let refreshTimer = null

onMounted(() => {
  fetchStatus()
  // 每 3 秒自动刷新
  refreshTimer = setInterval(fetchStatus, 3000)
})

function formatTime(ts) {
  if (!ts) return '--'
  const d = new Date(ts * 1000)
  return d.toLocaleString('zh-CN', { hour12: false })
}

onUnmounted(() => {
  if (refreshTimer) {
    clearInterval(refreshTimer)
    refreshTimer = null
  }
  if (uptimeTimer) {
    clearInterval(uptimeTimer)
    uptimeTimer = null
  }
})
</script>

<style scoped>
.sys-status {
  padding: 16px;
}

.sys-status__title {
  margin: 0 0 16px 0;
  font-size: 18px;
  font-weight: 600;
}

/* ── 概览卡片 ── */
.sys-status__overview {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}

.sys-status__overview-card {
  text-align: center;
}

.sys-status__overview-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
}

.sys-status__label {
  font-size: 13px;
  color: #666;
}

/* ── 详细卡片 ── */
.sys-status__details {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  gap: 12px;
}

.sys-status__detail-card {
  min-width: 0;
}

.sys-status__card-header {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

/* ── 进度条布局 ── */
.sys-status__metrics {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.sys-status__metric {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sys-status__metric-label {
  font-size: 12px;
  color: #666;
}

.sys-status__metric-info {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: #999;
}

/* ── 运行时长 ── */
.sys-status__uptime {
  text-align: center;
  padding: 8px 0;
}

.sys-status__uptime-label {
  font-size: 12px;
  color: #666;
  margin-bottom: 4px;
}

.sys-status__uptime-value {
  font-size: 20px;
  font-weight: 600;
  color: #409eff;
  font-family: monospace;
}

/* ── 操作按钮 ── */
.sys-status__actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* ── 响应式 ── */
@media (max-width: 1000px) {
  .sys-status__overview {
    grid-template-columns: repeat(2, 1fr);
  }
  .sys-status__details {
    grid-template-columns: 1fr;
  }
}
</style>
