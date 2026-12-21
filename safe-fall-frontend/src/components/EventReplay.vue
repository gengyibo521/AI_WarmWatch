<template>
  <el-dialog
    :model-value="visible"
    title="🔁 音视频回放（最近 10 秒）"
    width="720px"
    top="5vh"
    destroy-on-close
    @update:model-value="$emit('update:visible', $event)"
  >
    <div class="replay">
      <!-- 视频回放 -->
      <div class="replay__video-wrapper">
        <video
          v-if="videoUrl"
          :src="videoUrl"
          ref="videoRef"
          controls
          autoplay
          class="replay__video"
          @timeupdate="onTimeUpdate"
          @loadedmetadata="onLoaded"
        >
          您的浏览器不支持视频播放
        </video>
        <div v-else class="replay__no-video">
          <el-icon :size="48"><VideoCamera /></el-icon>
          <p>暂无关联视频</p>
        </div>
      </div>

      <!-- 回放信息 -->
      <div class="replay__info">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="事件 ID">{{ event?.id || '--' }}</el-descriptions-item>
          <el-descriptions-item label="报警级别">
            <el-tag :type="levelTagType(event?.level)" size="small" effect="dark">
              {{ levelLabel(event?.level) }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="发生时间">{{ event?.timestamp || '--' }}</el-descriptions-item>
          <el-descriptions-item label="置信度">
            <span :style="{ color: (event?.confidence || 0) >= 0.7 ? '#f56c6c' : '#67c23a' }">
              {{ ((event?.confidence || 0) * 100).toFixed(1) }}%
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="描述" :span="2">{{ event?.description || '无描述' }}</el-descriptions-item>
          <el-descriptions-item label="回放进度">
            <el-progress :percentage="progressPct" :stroke-width="12" :status="progressStatus" />
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <!-- 操作按钮 -->
      <div class="replay__actions">
        <el-button type="primary" :icon="VideoPlay" @click="replay" :disabled="!videoUrl">
          重新播放
        </el-button>
        <el-button :icon="Download" @click="downloadVideo" :disabled="!videoUrl">
          下载视频
        </el-button>
        <span class="replay__hint">提示：回放默认截取关联视频的前 10 秒</span>
      </div>
    </div>
  </el-dialog>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { VideoCamera, VideoPlay, Download } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

const props = defineProps({
  visible: { type: Boolean, default: false },
  event: { type: Object, default: null },
  videoUrl: { type: String, default: '' },
})

const emit = defineEmits(['update:visible'])

const videoRef = ref(null)
const progressPct = ref(0)
const MAX_DURATION = 10 // 最多回放 10 秒

const progressStatus = computed(() => {
  if (progressPct.value >= 100) return 'success'
  if (progressPct.value >= 80) return 'warning'
  return ''
})

// ── 格式化 ──────────────────────────────────────────────

function levelTagType(level) {
  const map = { low: 'warning', medium: 'danger', high: 'danger' }
  return map[level] || 'info'
}

function levelLabel(level) {
  const map = { low: '低', medium: '中', high: '高' }
  return map[level] || level
}

// ── 回放逻辑 ───────────────────────────────────────────

function onLoaded() {
  const video = videoRef.value
  if (!video) return
  // 如果视频超过 10 秒，限制播放范围
  if (video.duration > MAX_DURATION) {
    video.currentTime = video.duration - MAX_DURATION
  }
}

function onTimeUpdate() {
  const video = videoRef.value
  if (!video || !video.duration) return
  const effectiveStart = Math.max(0, video.duration - MAX_DURATION)
  const effectiveDuration = Math.min(MAX_DURATION, video.duration)
  const played = video.currentTime - effectiveStart
  progressPct.value = Math.min(100, Math.round((played / effectiveDuration) * 100))

  // 超过 10 秒范围则暂停
  if (video.currentTime > effectiveStart + MAX_DURATION) {
    video.pause()
  }
}

function replay() {
  const video = videoRef.value
  if (!video) return
  video.currentTime = Math.max(0, video.duration - MAX_DURATION)
  progressPct.value = 0
  video.play().catch(() => {})
}

function downloadVideo() {
  if (!props.videoUrl) return
  const a = document.createElement('a')
  a.href = props.videoUrl
  a.download = `event_${props.event?.id || 'unknown'}.mp4`
  a.click()
  ElMessage.success('开始下载')
}

// 关闭时重置
watch(() => props.visible, (val) => {
  if (!val) {
    progressPct.value = 0
  }
})
</script>

<style scoped>
.replay__video-wrapper {
  background: #000;
  border-radius: 8px;
  overflow: hidden;
  margin-bottom: 16px;
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 300px;
}

.replay__video {
  width: 100%;
  max-height: 60vh;
  object-fit: contain;
}

.replay__no-video {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 48px 0;
  color: #999;
}

.replay__no-video p {
  margin: 0;
  font-size: 14px;
}

.replay__info {
  margin-bottom: 12px;
}

.replay__actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.replay__hint {
  font-size: 12px;
  color: #909399;
  margin-left: auto;
}
</style>
