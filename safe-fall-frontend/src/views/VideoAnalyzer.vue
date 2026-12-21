<template>
  <div class="analyzer">
    <!-- 标题区域 -->
    <el-card class="analyzer__header-card">
      <template #header>
        <div class="analyzer__header">
          <span class="analyzer__title">📹 视频跌倒模拟分析</span>
          <el-tooltip content="上传视频 → 逐帧初筛 → Qwen 多模态精判" placement="bottom">
            <el-icon style="color:#999;cursor:help;"><InfoFilled /></el-icon>
          </el-tooltip>
        </div>
      </template>

      <el-upload
        drag
        accept="video/*"
        :auto-upload="false"
        :show-file-list="false"
        :on-change="handleFileSelect"
        class="analyzer__upload"
      >
        <el-icon class="el-icon--upload" :size="40"><Upload /></el-icon>
        <div class="el-upload__text">
          拖拽视频到此处，或 <em>点击选择</em>
        </div>
        <template #tip>
          <div class="analyzer__upload-tip">支持 mp4 / avi / mov 格式，建议长度 5~15 秒</div>
        </template>
      </el-upload>

      <div v-if="selectedFile" class="analyzer__file-info">
        <el-icon><VideoCamera /></el-icon>
        <span class="analyzer__file-name">{{ selectedFile.name }}</span>
        <span class="analyzer__file-size">({{ (selectedFile.size / 1024 / 1024).toFixed(1) }} MB)</span>
      </div>

      <div class="analyzer__actions">
        <el-button
          type="primary"
          size="large"
          :disabled="!selectedFile || analyzing"
          :loading="analyzing"
          @click="startAnalysis"
        >
          {{ analyzing ? '分析中...' : '开始分析' }}
        </el-button>
        <el-button :disabled="!selectedFile" @click="clearFile">清除选择</el-button>
      </div>
    </el-card>

    <!-- 分析结果 -->
    <template v-if="uploadResult">
      <!-- 初筛汇总 -->
      <el-card class="analyzer__section">
        <template #header>
          <div class="analyzer__section-header">
            <span>🔍 初步筛选结果</span>
            <el-tag
              :type="screening.triggered ? 'warning' : 'success'"
              size="small"
              effect="dark"
            >
              {{ screening.triggered ? '检测到可疑事件' : '未检测到可疑事件' }}
            </el-tag>
          </div>
        </template>

        <el-descriptions :column="4" border size="small">
          <el-descriptions-item label="总帧数">{{ screening.total_frames }}</el-descriptions-item>
          <el-descriptions-item label="处理帧数">{{ screening.processed_frames }}</el-descriptions-item>
          <el-descriptions-item label="最高得分">
            <span :style="{ color: screening.max_score > 0.6 ? '#e6a23c' : '#67c23a', fontWeight: 700 }">
              {{ (screening.max_score * 100).toFixed(1) }}%
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="分析耗时">{{ screening.analysis_duration_sec }}s</el-descriptions-item>
          <el-descriptions-item label="触发帧" v-if="screening.triggered">
            第 {{ screening.triggered_frame }} 帧
          </el-descriptions-item>
          <el-descriptions-item label="身高基线" v-if="screening.height_baseline">
            {{ screening.height_baseline.toFixed(1) }}
          </el-descriptions-item>
        </el-descriptions>
      </el-card>

      <!-- Qwen 精判结果 -->
      <el-card v-if="judgement" class="analyzer__section">
        <template #header>
          <div class="analyzer__section-header">
            <span>🧠 Qwen 多模态精判</span>
            <el-tag
              :type="judgement.is_fall ? 'danger' : 'success'"
              size="small"
              effect="dark"
            >
              {{ judgement.is_fall ? '确认跌倒' : '误报排除' }}
            </el-tag>
          </div>
        </template>

        <el-descriptions :column="4" border size="small">
          <el-descriptions-item label="置信度">
            <span :style="{ color: judgement.confidence > 0.8 ? '#e6a23c' : '#67c23a', fontWeight: 700 }">
              {{ (judgement.confidence * 100).toFixed(1) }}%
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="紧急等级">
            <el-tag
              :type="judgement.urgency === 'high' ? 'danger' : judgement.urgency === 'medium' ? 'warning' : 'info'"
              size="small"
            >
              {{ { high: '高', medium: '中', low: '低' }[judgement.urgency] || judgement.urgency }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="分析耗时">{{ judgement.elapsed_sec }}s</el-descriptions-item>
          <el-descriptions-item label="初筛得分">
            {{ (screening.max_score * 100).toFixed(1) }}%
          </el-descriptions-item>
        </el-descriptions>

        <el-alert
          v-if="judgement.description"
          :title="judgement.description"
          type="info"
          :closable="false"
          show-icon
          style="margin-top:12px;"
        />
      </el-card>

      <!-- 逐帧检测详情 -->
      <el-card class="analyzer__section">
        <template #header>
          <div class="analyzer__section-header">
            <span>📋 逐帧检测数据</span>
            <el-tag size="small" type="info">{{ screening.frames.length }} 帧</el-tag>
          </div>
        </template>

        <!-- 得分趋势简图 -->
        <div class="analyzer__chart" ref="chartRef">
          <div
            v-for="(f, i) in chartData"
            :key="i"
            class="analyzer__chart-bar"
            :style="{
              height: Math.max(f.score * 120, 2) + 'px',
              background: f.triggered
                ? 'linear-gradient(180deg, #f56c6c, #e54545)'
                : f.score > 0.5
                  ? 'linear-gradient(180deg, #e6a23c, #d48806)'
                  : 'linear-gradient(180deg, #67c23a, #529b2e)',
              opacity: f.landmarks_detected ? 1 : 0.35,
            }"
            :title="`帧 ${f.frame}: 得分 ${(f.score * 100).toFixed(1)}%${f.triggered ? ' ⚠️触发' : ''}`"
          />
        </div>

        <!-- 数据表格 -->
        <el-table
          :data="screening.frames"
          stripe
          border
          size="small"
          max-height="420"
          style="width:100%;margin-top:12px;"
          :default-sort="{ prop: 'frame', order: 'ascending' }"
        >
          <el-table-column prop="frame" label="帧号" width="70" sortable />
          <el-table-column label="得分" width="110" sortable prop="score">
            <template #default="{ row }">
              <span :style="{ color: row.score > 0.6 ? '#e6a23c' : row.score > 0.3 ? '#909399' : '#67c23a', fontWeight: row.triggered ? 700 : 400 }">
                {{ (row.score * 100).toFixed(1) }}%
              </span>
            </template>
          </el-table-column>
          <el-table-column label="触发" width="65" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.triggered" type="danger" size="small" effect="dark">是</el-tag>
              <span v-else style="color:#999;">否</span>
            </template>
          </el-table-column>
          <el-table-column prop="hip_speed" label="髋部速度" width="100" sortable>
            <template #default="{ row }">{{ row.hip_speed.toFixed(3) }}</template>
          </el-table-column>
          <el-table-column prop="hip_speed_score" label="速度得分" width="100" sortable>
            <template #default="{ row }">{{ (row.hip_speed_score * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column prop="height_ratio" label="身高比" width="90" sortable>
            <template #default="{ row }">{{ row.height_ratio.toFixed(3) }}</template>
          </el-table-column>
          <el-table-column prop="height_score" label="高度得分" width="100" sortable>
            <template #default="{ row }">{{ (row.height_score * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column prop="confidence" label="姿态置信度" width="110" sortable>
            <template #default="{ row }">{{ (row.confidence * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column label="关键点" width="80" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.landmarks_detected" type="success" size="small" effect="plain">检测到</el-tag>
              <span v-else style="color:#999;">-</span>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>

    <!-- 无结果时的提示 -->
    <el-empty v-else-if="!selectedFile" description="请上传视频文件开始分析" :image-size="120">
      <template #image>
        <svg width="120" height="120" viewBox="0 0 24 24" fill="none" stroke="#ccc" stroke-width="1">
          <rect x="2" y="4" width="20" height="14" rx="2" />
          <path d="M8 18h8" />
          <polygon points="10,8 16,12 10,16" fill="#ddd" stroke="#bbb" />
        </svg>
      </template>
    </el-empty>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { Upload, InfoFilled, VideoCamera } from '@element-plus/icons-vue'
import axios from 'axios'

const API_BASE = `http://${location.hostname}:8000`

// ── 上传状态 ──
const selectedFile = ref(null)
const analyzing = ref(false)
const uploadResult = ref(null)

// ── 文件选择 ──
function handleFileSelect(file) {
  selectedFile.value = file.raw
  uploadResult.value = null
}

function clearFile() {
  selectedFile.value = null
  uploadResult.value = null
}

// ── 计算属性：初筛 & 精判 ──
const screening = computed(() => {
  if (!uploadResult.value) return { triggered: false, max_score: 0, frames: [] }
  return uploadResult.value.screening
})

const judgement = computed(() => {
  if (!uploadResult.value) return null
  return uploadResult.value.judgement
})

// 用于趋势图的简化数据（每 2 帧取一个，避免密集）
const chartData = computed(() => {
  const frames = screening.value.frames || []
  if (frames.length <= 60) return frames
  // 超过 60 帧时降采样
  const step = Math.ceil(frames.length / 60)
  return frames.filter((_, i) => i % step === 0)
})

// ── 主分析逻辑 ──
async function startAnalysis() {
  if (!selectedFile.value) return
  analyzing.value = true
  uploadResult.value = null

  const fd = new FormData()
  fd.append('file', selectedFile.value)

  try {
    const res = await axios.post(`${API_BASE}/api/analyze/video`, fd, {
      timeout: 180000,
      headers: { 'Content-Type': 'multipart/form-data' },
    })

    if (res.data.status === 'ok') {
      uploadResult.value = res.data.result

      const scr = res.data.result.screening
      const jdg = res.data.result.judgement

      if (jdg) {
        ElMessage({
          type: jdg.is_fall ? 'error' : 'success',
          message: `初筛触发 (得分 ${(scr.max_score * 100).toFixed(1)}%) → Qwen 精判: ${jdg.is_fall ? '⚠️ 确认跌倒' : '✅ 误报排除'} (${(jdg.confidence * 100).toFixed(1)}%)`,
          duration: 5000,
        })
      } else if (scr.triggered) {
        ElMessage.warning(`初筛触发 (最大得分 ${(scr.max_score * 100).toFixed(1)}%)，但 Qwen 精判未配置`)
      } else {
        ElMessage.success(`分析完成，未检测到可疑事件 (最高得分 ${(scr.max_score * 100).toFixed(1)}%)`)
      }
    } else {
      ElMessage.error(res.data.message || '分析失败')
    }
  } catch (e) {
    ElMessage.error(`请求失败: ${e.message}`)
  } finally {
    analyzing.value = false
  }
}
</script>

<style scoped>
.analyzer {
  max-width: 1100px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.analyzer__header {
  display: flex;
  align-items: center;
  gap: 8px;
}

.analyzer__title {
  font-size: 16px;
  font-weight: 700;
}

.analyzer__upload {
  margin-bottom: 8px;
}

.analyzer__upload-tip {
  color: #999;
  font-size: 12px;
  margin-top: 4px;
}

.analyzer__file-info {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  background: #f5f7fa;
  border-radius: 8px;
  font-size: 13px;
  margin-bottom: 12px;
}

.analyzer__file-name {
  font-weight: 600;
  color: #303133;
}

.analyzer__file-size {
  color: #999;
}

.analyzer__actions {
  display: flex;
  gap: 10px;
}

.analyzer__section {
  margin-top: 0;
}

.analyzer__section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
  font-size: 14px;
}

/* ── 得分趋势图 ── */
.analyzer__chart {
  display: flex;
  align-items: flex-end;
  gap: 2px;
  height: 130px;
  padding: 8px 4px;
  background: #fafafa;
  border-radius: 6px;
  border: 1px solid #ebeef5;
  overflow-x: auto;
}

.analyzer__chart-bar {
  min-width: 4px;
  flex: 1;
  max-width: 12px;
  border-radius: 2px 2px 0 0;
  transition: height 0.2s;
  cursor: pointer;
}

.analyzer__chart-bar:hover {
  opacity: 0.8;
  transform: scaleY(1.05);
  transform-origin: bottom;
}
</style>
