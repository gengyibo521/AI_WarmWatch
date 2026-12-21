<template>
  <el-dialog
    :model-value="visible"
    :title="`⚠️ 报警通知 - ${levelLabel(level)}`"
    :width="dialogWidth"
    top="5vh"
    :close-on-click-modal="false"
    destroy-on-close
    @update:model-value="$emit('update:visible', $event)"
  >
    <div class="alert-dialog">
      <!-- 等级图标 + 颜色条 -->
      <div class="alert-dialog__banner" :style="{ background: levelColor }">
        <span class="alert-dialog__banner-icon">{{ levelIcon }}</span>
        <span class="alert-dialog__banner-text">{{ levelLabel(level) }} 级别报警</span>
      </div>

      <!-- 报警详情 -->
      <div class="alert-dialog__body">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="报警级别">
            <el-tag :type="levelTagType" size="small" effect="dark">
              {{ levelLabel(level) }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="报警时间">{{ eventTime }}</el-descriptions-item>
          <el-descriptions-item label="置信度">
            <span :style="{ color: confidenceColor }">
              {{ (confidence * 100).toFixed(1) }}%
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="事件描述">{{ description || '无详细描述' }}</el-descriptions-item>
          <el-descriptions-item label="处理建议">
            <div class="alert-dialog__suggestion" :style="{ borderLeftColor: levelColor }">
              {{ suggestion }}
            </div>
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <!-- 操作按钮 -->
      <div class="alert-dialog__footer">
        <el-button type="primary" @click="handleAcknowledge" :loading="ackLoading">
          确认收到
        </el-button>
        <el-button @click="handleViewLog" v-if="eventId">
          查看详情
        </el-button>
        <el-button @click="handleClose" text>稍后处理</el-button>
      </div>
    </div>
  </el-dialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'

const props = defineProps({
  visible: { type: Boolean, default: false },
  level: { type: String, default: 'low' },    // low / medium / high
  message: { type: String, default: '' },
  description: { type: String, default: '' },
  confidence: { type: Number, default: 0 },
  eventTime: { type: String, default: '' },
  eventId: { type: [String, Number], default: null },
})

const emit = defineEmits(['update:visible', 'acknowledge'])

const router = useRouter()
const ackLoading = ref(false)

// ── 等级映射 ───────────────────────────────────────────

const LEVEL_MAP = {
  low: {
    color: '#e6a23c',
    icon: '🟡',
    tagType: 'warning',
    suggestion: '检查摄像头画面，确认老人状态。建议调取最近 1 分钟的视频查看。',
  },
  medium: {
    color: '#f56c6c',
    icon: '🟠',
    tagType: 'warning',
    suggestion: '联系监护人，查看实时画面确认。建议同时查看 10 秒回放记录。',
  },
  high: {
    color: '#f56c6c',
    icon: '🔴',
    tagType: 'danger',
    suggestion: '立即联系监护人并拨打急救电话 120！这是高优先级跌倒报警。',
  },
}

const levelColor = computed(() => LEVEL_MAP[props.level]?.color || '#909399')
const levelIcon = computed(() => LEVEL_MAP[props.level]?.icon || '⚪')
const levelTagType = computed(() => LEVEL_MAP[props.level]?.tagType || 'info')
const suggestion = computed(() => LEVEL_MAP[props.level]?.suggestion || '请及时处理')

const dialogWidth = computed(() => '520px')

function levelLabel(level) {
  const map = { low: '低', medium: '中', high: '高' }
  return map[level] || level
}

const confidenceColor = computed(() => {
  const c = props.confidence
  if (c >= 0.7) return '#f56c6c'
  if (c >= 0.4) return '#e6a23c'
  return '#67c23a'
})

// ── 操作 ───────────────────────────────────────────────

async function handleAcknowledge() {
  ackLoading.value = true
  try {
    emit('acknowledge', props.eventId)
    ElMessage.success('已确认报警')
    emit('update:visible', false)
  } catch {
    ElMessage.error('确认失败')
  } finally {
    ackLoading.value = false
  }
}

function handleViewLog() {
  emit('update:visible', false)
  if (props.eventId) {
    router.push('/logs')
  }
}

function handleClose() {
  emit('update:visible', false)
}
</script>

<style scoped>
.alert-dialog__banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 16px 20px;
  border-radius: 8px;
  margin-bottom: 16px;
  color: #fff;
  font-size: 18px;
  font-weight: 600;
}

.alert-dialog__banner-icon {
  font-size: 28px;
}

.alert-dialog__body {
  margin-bottom: 16px;
}

.alert-dialog__suggestion {
  padding: 10px 14px;
  background: #fafafa;
  border-left: 4px solid #e6a23c;
  border-radius: 4px;
  font-size: 13px;
  line-height: 1.6;
  color: #333;
}

.alert-dialog__footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
