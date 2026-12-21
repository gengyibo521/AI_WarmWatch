<template>
  <div class="monitor">
    <el-card class="monitor__video-card">
      <template #header>
        <div class="monitor__header">
          <div class="monitor__header-left">
            <span class="monitor__title">实时监控</span>
            <StatusBadge
              :state="detectionState"
              :confidence="confidence"
              class="monitor__badge"
            />
          </div>
          <div class="monitor__header-right">
            <!-- 连接状态 -->
            <el-tag
              :type="connected ? 'success' : 'danger'"
              size="small"
              effect="dark"
            >
              {{ connected ? '已连接' : '未连接' }}
            </el-tag>
            <!-- 采集控制 -->
            <el-button
              :type="capturing ? 'danger' : 'primary'"
              size="small"
              :loading="captureLoading"
              @click="toggleCapture"
            >
              {{ capturing ? '停止采集' : '开始采集' }}
            </el-button>
            <!-- 对话按钮 -->
            <el-button size="small" type="success" @click="talkVisible = true">
              <el-icon><Headset /></el-icon>
              对话
            </el-button>
            <!-- 全屏按钮 -->
            <el-button size="small" @click="toggleFullscreen">
              <el-icon><FullScreen /></el-icon>
            </el-button>
          </div>
        </div>
      </template>

      <!-- 视频画面区域 -->
      <PoseCanvas
        ref="poseCanvasRef"
        :image-src="currentFrame"
        :landmarks="currentLandmarks"
      />

      <!-- 底部状态栏 -->
      <div class="monitor__footer">
        <div class="monitor__stats">
          <span class="monitor__stat-item">FPS: {{ fps }}</span>
          <span class="monitor__stat-item">分辨率: {{ frameWidth }}×{{ frameHeight }}</span>
          <span class="monitor__stat-item">置信度: {{ (confidence * 100).toFixed(1) }}%</span>
          <span class="monitor__stat-item">
            <el-icon><Monitor /></el-icon>
            CPU: {{ sysStatus.cpu }}%
          </span>
          <span class="monitor__stat-item">
            <el-icon><Cpu /></el-icon>
            内存: {{ sysStatus.memory }}%
          </span>
          <span class="monitor__stat-item">
            摄像头:
            <span
              class="monitor__stat-dot"
              :class="sysStatus.camera ? 'monitor__stat-dot--green' : 'monitor__stat-dot--red'"
            />
            {{ sysStatus.camera ? '运行中' : '未启动' }}
          </span>
        </div>
        <div class="monitor__time">
          最后更新: {{ lastUpdateTime }}
        </div>
      </div>
    </el-card>

    <!-- 报警列表 -->
    <el-card class="monitor__alert-card">
      <template #header>
        <div class="monitor__alert-header">
          <span>实时报警</span>
          <div class="monitor__alert-header-right">
            <el-tag v-if="qwenConfigured" size="small" type="success" effect="plain">
              Qwen 精判在线
            </el-tag>
            <el-tag v-else size="small" type="info" effect="plain">
              精判未配置
            </el-tag>
            <el-button
              size="small"
              text
              :disabled="alerts.length === 0"
              @click="clearAlerts"
            >
              清除全部
            </el-button>
          </div>
        </div>
      </template>

      <div v-if="alerts.length === 0" class="monitor__alert-empty">
        暂无报警
      </div>

      <el-timeline v-else>
        <el-timeline-item
          v-for="(alert, index) in alerts"
          :key="index"
          :type="alert.level === 'high' ? 'danger' : alert.level === 'medium' ? 'warning' : 'info'"
          :timestamp="formatTime(alert.timestamp)"
        >
          <div class="monitor__alert-item">
            <!-- 区分初筛报警和精判报警 -->
            <el-tag
              v-if="alert.from === 'judge'"
              size="small"
              type="warning"
              effect="dark"
              class="monitor__alert-tag"
            >
              Qwen 精判
            </el-tag>
            <el-tag
              v-else
              size="small"
              type="danger"
              effect="plain"
              class="monitor__alert-tag"
            >
              初筛
            </el-tag>
            <span :style="{ fontWeight: alert.level === 'high' ? 700 : 400 }">
              {{ alert.message }}
            </span>
          </div>
        </el-timeline-item>
      </el-timeline>
    </el-card>
  </div>

  <!-- 实时对话弹窗 -->
  <el-dialog v-model="talkVisible" title="实时对话" width="400px" :close-on-click-modal="false" @open="startTalkSession" @close="stopTalkSession" destroy-on-close>
    <div class="talk-panel">
      <div class="talk-info">
        <el-tag :type="talkConnected ? 'success' : 'danger'" size="small" effect="dark">
          {{ talkConnected ? '已连接' : '未连接' }}
        </el-tag>
        <el-tag v-if="talkActive" type="warning" size="small" effect="dark" class="talk-active-tag">说话中...</el-tag>
      </div>
      <div class="talk-actions">
        <el-button
          :type="talkActive ? 'danger' : 'primary'"
          @click="toggleTalk"
          :disabled="!talkConnected"
          :icon="Headset"
          round
          size="large"
        >
          {{ talkActive ? '停止对话' : '开始对话' }}
        </el-button>
      </div>
      <p class="talk-hint">{{ talkHint }}</p>
    </div>
  </el-dialog>
</template>

<script setup>
import { ref, reactive, onMounted, onUnmounted, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { FullScreen, Monitor, Cpu, Headset } from '@element-plus/icons-vue'
import { WSClient, getWSClient } from '../utils/ws.ts'
import StatusBadge from '../components/StatusBadge.vue'
import PoseCanvas from '../components/PoseCanvas.vue'
import axios from 'axios'

// ── 状态 ──────────────────────────────────────────────────

const API_BASE = `http://${location.hostname}:8000`

const connected = ref(false)
const capturing = ref(false)
const captureLoading = ref(false)
const detectionState = ref('normal')
const confidence = ref(0.0)
const currentFrame = ref('')
const currentLandmarks = ref([])
const fps = ref(0)
const frameWidth = ref(640)
const frameHeight = ref(480)
const lastUpdateTime = ref('--')
const alerts = reactive([])

// 阶段四: Qwen 精判状态
const qwenConfigured = ref(false)

// ── 系统状态（通过 HTTP 轮询获取） ────────────────────────
const sysStatus = ref({
  camera: false,
  running: false,
  cpu: 0,
  memory: 0,
  detection: 'idle',
  confidence: 0,
})

let wsClient = null
let frameCount = 0
let lastFpsTime = 0
let unsubscribe = null
let statusPollTimer = null

const poseCanvasRef = ref(null)

// ── 时间格式化 ────────────────────────────────────────────

function formatTime(ts) {
  if (!ts) return '--'
  const d = new Date(ts * 1000)
  return d.toLocaleTimeString('zh-CN', { hour12: false })
}

// ── WebSocket 连接 ───────────────────────────────────────

function setupWS() {
  wsClient = getWSClient({
    host: location.hostname,
    port: 8000,
    reconnectInterval: 3000,
    maxReconnects: 10,
  })

  unsubscribe = wsClient.onMessage((msg) => {
    switch (msg.type) {
      case 'frame':
        handleFrame(msg)
        break
      case 'status':
        handleStatus(msg)
        break
      case 'alert':
        handleAlert(msg)
        break
    }
  })

  // 连接状态监听（hack: 通过定时器轮询）
  const checkInterval = setInterval(() => {
    connected.value = wsClient?.connected ?? false
  }, 1000)

  wsClient.connect()

  // 清理
  onUnmounted(() => {
    clearInterval(checkInterval)
  })
}

// ── 消息处理 ──────────────────────────────────────────────

function handleFrame(msg) {
  // base64 → data URL
  currentFrame.value = `data:image/jpeg;base64,${msg.data}`

  // 提取姿态关键点（如果包含）
  if (msg.landmarks && Array.isArray(msg.landmarks)) {
    currentLandmarks.value = msg.landmarks
  }

  // 简单 FPS 统计
  frameCount++
  const now = performance.now()
  if (now - lastFpsTime >= 1000) {
    fps.value = frameCount
    frameCount = 0
    lastFpsTime = now
  }

  lastUpdateTime.value = formatTime(msg.timestamp)
}

function handleStatus(msg) {
  detectionState.value = msg.state
  confidence.value = msg.confidence
}

function handleAlert(msg) {
  // 判断是否为 Qwen 精判结果（消息以 [精判] 开头）
  const isJudge = msg.message && msg.message.startsWith('[精判]')
  alerts.unshift({
    ...msg,
    from: isJudge ? 'judge' : 'screening',
  })
  // 最多保留 50 条
  if (alerts.length > 50) {
    alerts.length = 50
  }

  // 高/中级别报警弹出通知
  if (msg.level === 'high') {
    ElMessage.error(msg.message)
  } else if (msg.level === 'medium') {
    ElMessage.warning(msg.message)
  }
}

// ── 采集控制 ─────────────────────────────────────────────

async function toggleCapture() {
  captureLoading.value = true
  try {
    if (capturing.value) {
      await axios.post(`${API_BASE}/api/capture/stop`)
      capturing.value = false
      ElMessage.success('采集已停止')
    } else {
      await axios.post(`${API_BASE}/api/capture/start`)
      capturing.value = true
      ElMessage.success('采集已启动')
    }
  } catch (e) {
    ElMessage.error('操作失败: ' + (e.message || '未知错误'))
  } finally {
    captureLoading.value = false
  }
}

// ── 全屏 ─────────────────────────────────────────────────

function toggleFullscreen() {
  const el = document.querySelector('.monitor__video-card .el-card__body')
  if (!el) return

  if (document.fullscreenElement) {
    document.exitFullscreen()
  } else {
    el.requestFullscreen().catch(() => {
      // 某些浏览器可能不支持
    })
  }
}

// ── 系统状态轮询 ──────────────────────────────────────────

async function pollSysStatus() {
  try {
    const res = await axios.get(`${API_BASE}/api/status`)
    if (res.data && res.data.status === 'ok') {
      const data = res.data.data || {}
      sysStatus.value = data
      // 同步摄像头采集状态
      capturing.value = !!data.camera
    }
  } catch {
    // 服务未就绪
  }

  // 阶段四: 轮询 Qwen 精判状态
  try {
    const qRes = await axios.get(`${API_BASE}/api/qwen/status`)
    if (qRes.data && qRes.data.status === 'ok') {
      qwenConfigured.value = !!qRes.data.configured
    }
  } catch {
    // ignore
  }
}

// ── 清理报警 ─────────────────────────────────────────────

function clearAlerts() {
  alerts.length = 0
}

// ── 实时对话（WAV PCM 回环） ──────────────────────────────

const talkVisible = ref(false)
const talkConnected = ref(false)
const talkActive = ref(false)
let talkWs = null
let talkStream = null
let talkAudioCtx = null
let talkProcessor = null
let talkSource = null

const talkHint = computed(() => {
  if (talkActive.value) return '正在采集麦克风并回放 — PC 模拟模式'
  if (!talkConnected.value) return '连接中...'
  return '点击按钮开始与硬件端对话（PC 模式为回环测试，您将听到自己的声音）'
})

function startTalkSession() {
  const url = `ws://${location.hostname}:8000/ws/talk`
  talkWs = new WebSocket(url)
  talkWs.binaryType = 'arraybuffer'
  talkWs.onopen = () => { talkConnected.value = true }
  talkWs.onclose = () => { talkConnected.value = false }
  talkWs.onerror = () => { talkConnected.value = false }

  // 收到 WAV 音频 → 直接播放
  talkAudioCtx = new AudioContext()
  talkWs.onmessage = (e) => {
    if (!(e.data instanceof ArrayBuffer) || !talkActive.value) return
    talkAudioCtx.decodeAudioData(e.data.slice(0)).then((buf) => {
      const src = talkAudioCtx.createBufferSource()
      src.buffer = buf
      src.connect(talkAudioCtx.destination)
      src.start()
    }).catch(() => {})
  }
}

function stopTalkSession() {
  talkActive.value = false
  stopMedia()
  if (talkWs) { talkWs.close(); talkWs = null }
  talkConnected.value = false
}

// ── WAV 编码 ────────────────────────────────────────────

function encodeWAV(samples, sampleRate) {
  const len = samples.length
  const buffer = new ArrayBuffer(44 + len * 2)
  const dv = new DataView(buffer)
  const w = (off, str) => { for (let i = 0; i < str.length; i++) dv.setUint8(off + i, str.charCodeAt(i)) }
  w(0, 'RIFF'); dv.setUint32(4, 36 + len * 2, true)
  w(8, 'WAVE'); w(12, 'fmt '); dv.setUint32(16, 16, true)
  dv.setUint16(20, 1, true)         // PCM
  dv.setUint16(22, 1, true)         // mono
  dv.setUint32(24, sampleRate, true)
  dv.setUint32(28, sampleRate * 2, true)
  dv.setUint16(32, 2, true)
  dv.setUint16(34, 16, true)
  w(36, 'data'); dv.setUint32(40, len * 2, true)
  for (let i = 0; i < len; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]))
    dv.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true)
  }
  return buffer
}

// ── 开始/停止采集 ───────────────────────────────────────

async function toggleTalk() {
  if (talkActive.value) { talkActive.value = false; stopMedia(); return }
  try {
    talkStream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const sr = talkAudioCtx.sampleRate
    talkSource = talkAudioCtx.createMediaStreamSource(talkStream)
    talkProcessor = talkAudioCtx.createScriptProcessor(4096, 1, 1)
    talkSource.connect(talkProcessor)
    // 不 connect destination，避免麦克风直接喇叭啸叫

    talkProcessor.onaudioprocess = (e) => {
      if (!talkActive.value) return
      const input = e.inputBuffer.getChannelData(0)
      const wav = encodeWAV(input, sr)
      if (talkWs && talkWs.readyState === WebSocket.OPEN) talkWs.send(wav)
    }
    talkActive.value = true
  } catch (e) {
    ElMessage.error('无法访问麦克风: ' + e.message)
  }
}

function stopMedia() {
  if (talkProcessor) { talkProcessor.disconnect(); talkProcessor = null }
  if (talkSource) { talkSource.disconnect(); talkSource = null }
  if (talkStream) { talkStream.getTracks().forEach(t => t.stop()); talkStream = null }
}

// ── 生命周期 ─────────────────────────────────────────────

onMounted(() => {
  setupWS()
  pollSysStatus()
  // 每 2 秒轮询系统状态
  statusPollTimer = setInterval(pollSysStatus, 2000)
})

onUnmounted(() => {
  if (statusPollTimer) {
    clearInterval(statusPollTimer)
    statusPollTimer = null
  }
  if (unsubscribe) {
    unsubscribe()
  }
  if (wsClient) {
    wsClient.disconnect()
  }
})
</script>

<style scoped>
.monitor {
  display: grid;
  grid-template-columns: 1fr 320px;
  gap: 16px;
  height: calc(100vh - 80px);
  padding: 16px;
}

.monitor__video-card {
  display: flex;
  flex-direction: column;
}

.monitor__video-card :deep(.el-card__body) {
  flex: 1;
  display: flex;
  flex-direction: column;
  padding: 12px;
}

.monitor__header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.monitor__header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.monitor__header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.monitor__title {
  font-size: 16px;
  font-weight: 600;
}

.monitor__badge {
  font-size: 12px;
}

.monitor__footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid #eee;
  font-size: 12px;
  color: #888;
}

.monitor__stats {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
}

.monitor__stat-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}

.monitor__stat-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  display: inline-block;
}

.monitor__stat-dot--green { background: #67c23a; }
.monitor__stat-dot--red { background: #f56c6c; }
.monitor__stat-dot--orange { background: #e6a23c; }

.monitor__alert-card {
  max-height: calc(100vh - 80px);
  overflow-y: auto;
}

.monitor__alert-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.monitor__alert-empty {
  text-align: center;
  padding: 40px 0;
  color: #999;
  font-size: 14px;
}

.monitor__alert-item {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}

.monitor__alert-tag {
  flex-shrink: 0;
  margin-top: 1px;
}

.monitor__alert-header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.monitor__time {
  white-space: nowrap;
}

/* 实时对话 */
.talk-panel { text-align: center; padding: 16px 0; }
.talk-info { display: flex; justify-content: center; gap: 8px; margin-bottom: 24px; }
.talk-active-tag { animation: pulse 1s ease-in-out infinite; }
@keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.5; } }
.talk-actions { margin-bottom: 16px; }
.talk-hint { color: #909399; font-size: 13px; margin: 0; }

/* 响应式 */
@media (max-width: 900px) {
  .monitor {
    grid-template-columns: 1fr;
    padding: 8px;
  }
  .monitor__alert-card {
    max-height: 300px;
  }
}
</style>
