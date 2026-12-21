<template>
  <div class="settings">
    <el-card>
      <template #header>
        <span>⚙️ 系统配置</span>
      </template>

      <el-form label-width="160px" label-position="left">
        <!-- 初筛参数 -->
        <el-divider content-position="left">📐 初筛参数</el-divider>
        <el-form-item label="初筛速度阈值">
          <el-input-number :min="0" :max="10" :step="0.1" v-model="form.speedThreshold" />
          <span class="settings__hint">髋部速度超过此值触发初筛（默认 2.5）</span>
        </el-form-item>
        <el-form-item label="身高降幅阈值">
          <el-input-number :min="0" :max="1" :step="0.05" v-model="form.heightDropThreshold" />
          <span class="settings__hint">身高减少比例超过此值判定异常（默认 0.6）</span>
        </el-form-item>
        <el-form-item label="触发精判阈值">
          <el-input-number :min="0" :max="1" :step="0.05" v-model="form.triggerScore" />
          <span class="settings__hint">初筛得分超过此值触发 Qwen 精判（默认 0.5）</span>
        </el-form-item>

        <!-- 设备选择 -->
        <el-divider content-position="left">📷 采集设备</el-divider>
        <el-form-item label="采集来源">
          <el-radio-group v-model="form.deviceSource">
            <el-radio value="pc">电脑端（本机摄像头/麦克风）</el-radio>
            <el-radio value="hardware">硬件设备（行空板）</el-radio>
          </el-radio-group>
        </el-form-item>
        <template v-if="form.deviceSource === 'pc'">
          <el-form-item label="摄像头">
            <el-select v-model="form.cameraId" style="width:300px">
              <el-option
                v-for="cam in cameras"
                :key="cam.id"
                :label="cam.name"
                :value="cam.id"
              />
            </el-select>
            <el-button size="small" @click="refreshDevices" :loading="refreshing" style="margin-left:8px">刷新</el-button>
          </el-form-item>
          <el-form-item label="麦克风">
            <el-select v-model="form.audioDeviceIndex" placeholder="使用系统默认" clearable style="width:300px">
              <el-option
                v-for="d in audioDevices"
                :key="d.index"
                :label="d.name"
                :value="d.index"
              />
            </el-select>
          </el-form-item>
        </template>
        <template v-else>
          <!-- 硬件设备状态面板 -->
          <el-form-item label="连接状态">
            <el-tag :type="hardwareStatus.connected ? 'success' : 'danger'" effect="dark">
              {{ hardwareStatus.connected ? '在线' : '离线' }}
            </el-tag>
            <el-button size="small" @click="refreshHardwareStatus" :loading="hardwareRefreshing" style="margin-left:8px">
              刷新状态
            </el-button>
          </el-form-item>
          <template v-if="hardwareStatus.connected">
            <el-form-item label="连接 ID">
              <el-tag type="info">{{ hardwareStatus.connection_id }}</el-tag>
            </el-form-item>
            <el-form-item label="连接时长">
              <span>{{ formatDuration(hardwareStatus.connected_at) }}</span>
            </el-form-item>
            <el-form-item label="摄像头状态">
              <el-tag :type="hardwareStatus.camera_online ? 'success' : 'danger'" size="small">
                {{ hardwareStatus.camera_online ? '在线' : '离线' }}
              </el-tag>
            </el-form-item>
            <el-form-item label="麦克风状态">
              <el-tag :type="hardwareStatus.mic_online ? 'success' : 'danger'" size="small">
                {{ hardwareStatus.mic_online ? '在线' : '离线' }}
              </el-tag>
            </el-form-item>
            <el-form-item label="帧率 (FPS)">
              <el-tag type="primary" size="small">{{ hardwareStatus.fps }} fps</el-tag>
            </el-form-item>
            <el-form-item label="已接收帧数">
              <span>{{ hardwareStatus.frames_received }} 帧</span>
            </el-form-item>
            <el-form-item label="最后心跳">
              <span>{{ formatTime(hardwareStatus.last_heartbeat) }}</span>
            </el-form-item>
            <el-form-item v-if="hardwareStatus.hardware_info && Object.keys(hardwareStatus.hardware_info).length > 0" label="硬件信息">
              <el-descriptions :column="2" border size="small">
                <el-descriptions-item v-for="(value, key) in hardwareStatus.hardware_info" :key="key" :label="key">
                  {{ value }}
                </el-descriptions-item>
              </el-descriptions>
            </el-form-item>
          </template>
          <el-form-item v-else label="提示">
            <el-text type="info">请在行空板上运行硬件客户端，设备将自动连接到 ws://{{ location.hostname }}:8000/ws/hardware</el-text>
          </el-form-item>
        </template>

        <!-- Qwen API -->
        <el-divider content-position="left">🤖 Qwen 大模型</el-divider>
        <el-form-item label="API Key">
          <el-input v-model="form.apiKey" type="password" show-password placeholder="输入通义千问 API Key" clearable />
        </el-form-item>

        <!-- 报警通道 -->
        <el-divider content-position="left">🚨 报警通道</el-divider>
        <el-form-item label="钉钉 WebHook">
          <el-input
            v-model="form.dingtalkWebhook"
            placeholder="REPLACE_WITH_WEBHOOK_URL"
            clearable
          />
        </el-form-item>
        <el-form-item label="企业微信 WebHook">
          <el-input
            v-model="form.wechatWebhook"
            placeholder="REPLACE_WITH_WEBHOOK_URL"
            clearable
          />
        </el-form-item>
        <el-form-item label="报警电话（预留）">
          <el-input v-model="form.alertPhone" placeholder="13800138000" clearable />
        </el-form-item>
        <el-form-item label="报警开关">
          <el-switch
            v-model="form.alertEnabled"
            active-text="开启报警推送"
            inactive-text="关闭报警推送"
          />
        </el-form-item>

        <!-- 保存按钮 -->
        <el-divider />
        <el-form-item>
          <el-button type="primary" @click="saveConfig" :loading="saving">
            保存全部配置
          </el-button>
          <el-button @click="loadConfig">
            刷新配置
          </el-button>
          <el-tag v-if="savedTime" type="success" size="small" effect="plain">
            上次保存: {{ savedTime }}
          </el-tag>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted, onUnmounted } from 'vue'
import axios from 'axios'
import { ElMessage } from 'element-plus'

const API_BASE = `http://${location.hostname}:8000`

const form = reactive({
  speedThreshold: 2.5,
  heightDropThreshold: 0.6,
  triggerScore: 0.5,
  apiKey: '',
  dingtalkWebhook: '',
  wechatWebhook: '',
  alertPhone: '',
  alertEnabled: true,
  deviceSource: 'pc',
  cameraId: 0,
  audioDeviceIndex: null,
})

const cameras = ref([])
const audioDevices = ref([])
const refreshing = ref(false)
const saving = ref(false)
const savedTime = ref('')

// 硬件设备状态
const hardwareStatus = reactive({
  connected: false,
  connection_id: '',
  connected_at: 0,
  last_heartbeat: 0,
  camera_online: false,
  mic_online: false,
  frames_received: 0,
  fps: 0,
  hardware_info: {},
})
const hardwareRefreshing = ref(false)
let hardwarePollingTimer = null

// ── 加载设备列表 ─────────────────────────────────────────

async function refreshHardwareStatus() {
  hardwareRefreshing.value = true
  try {
    const res = await axios.get(`${API_BASE}/api/hardware/status`)
    if (res.data && res.data.status === 'ok') {
      Object.assign(hardwareStatus, res.data.hardware)
    }
  } catch {
    hardwareStatus.connected = false
  } finally {
    hardwareRefreshing.value = false
  }
}

function formatDuration(startTime) {
  if (!startTime) return '--'
  const seconds = Math.floor(Date.now() / 1000 - startTime)
  if (seconds < 60) return `${seconds}秒`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}分${seconds % 60}秒`
  return `${Math.floor(seconds / 3600)}时${Math.floor((seconds % 3600) / 60)}分`
}

function formatTime(timestamp) {
  if (!timestamp) return '--'
  return new Date(timestamp * 1000).toLocaleTimeString('zh-CN', { hour12: false })
}

async function refreshDevices() {
  refreshing.value = true
  try {
    const [camRes, audRes] = await Promise.all([
      axios.get(`${API_BASE}/api/devices/cameras`),
      axios.get(`${API_BASE}/api/devices/audio`),
    ])
    if (camRes.data.status === 'ok') cameras.value = camRes.data.devices
    if (audRes.data.status === 'ok') audioDevices.value = audRes.data.devices
  } catch {
    ElMessage.warning('获取设备列表失败')
  } finally {
    refreshing.value = false
  }
}

// ── 加载配置 ─────────────────────────────────────────────

async function loadConfig() {
  try {
    // 加载检测参数
    const cfgRes = await axios.get(`${API_BASE}/api/config`)
    if (cfgRes.data && cfgRes.data.status === 'ok') {
      const c = cfgRes.data.config
      form.speedThreshold = c.hip_speed_threshold ?? 2.5
      form.heightDropThreshold = c.height_drop_threshold ?? 0.6
      form.triggerScore = c.trigger_score ?? 0.5
      form.apiKey = c.api_key ?? ''
    }

    // 加载设备配置
    try {
      const devRes = await axios.get(`${API_BASE}/api/devices/config`)
      if (devRes.data && devRes.data.status === 'ok') {
        const dc = devRes.data.config
        form.deviceSource = dc.source || 'pc'
        form.cameraId = dc.camera_id ?? 0
        form.audioDeviceIndex = dc.audio_device_index ?? null
      }
    } catch {
      // ignore
    }

    // 加载报警通道配置
    try {
      const fullAlertRes = await axios.get(`${API_BASE}/api/config/alert/full`)
      if (fullAlertRes.data && fullAlertRes.data.status === 'ok') {
        const ac = fullAlertRes.data.config
        form.dingtalkWebhook = ac.dingtalk_webhook || ''
        form.wechatWebhook = ac.wechat_webhook || ''
        form.alertPhone = ac.alert_phone || ''
      }
    } catch {
      // fallback: partial load ok
    }
  } catch (e) {
    ElMessage.warning('加载配置失败，使用默认值: ' + (e.message || ''))
  }
}

// ── 保存配置 ─────────────────────────────────────────────

async function saveConfig() {
  saving.value = true
  try {
    // 1. 保存检测参数
    await axios.post(`${API_BASE}/api/config`, {
      hip_speed_threshold: form.speedThreshold,
      height_drop_threshold: form.heightDropThreshold,
      trigger_score: form.triggerScore,
      api_key: form.apiKey,
    })

    // 2. 保存设备配置
    await axios.post(`${API_BASE}/api/devices/config`, {
      source: form.deviceSource,
      camera_id: form.cameraId,
      audio_device_index: form.audioDeviceIndex,
    })

    // 3. 保存报警通道
    await axios.post(`${API_BASE}/api/config/alert`, {
      dingtalk_webhook: form.dingtalkWebhook,
      wechat_webhook: form.wechatWebhook,
      alert_phone: form.alertPhone,
      alert_enabled: form.alertEnabled,
    })

    savedTime.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    ElMessage.success('全部配置已保存')
  } catch (e) {
    ElMessage.error('保存失败: ' + (e.message || ''))
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  loadConfig()
  refreshDevices()
  refreshHardwareStatus()
  // 每 3 秒轮询硬件状态
  hardwarePollingTimer = setInterval(() => {
    if (form.deviceSource === 'hardware') {
      refreshHardwareStatus()
    }
  }, 3000)
})

onUnmounted(() => {
  if (hardwarePollingTimer) {
    clearInterval(hardwarePollingTimer)
  }
})
</script>

<style scoped>
.settings {
  padding: 16px;
}

.settings__hint {
  font-size: 12px;
  color: #909399;
  margin-left: 12px;
}
</style>
