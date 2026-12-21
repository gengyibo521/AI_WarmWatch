<template>
  <div class="logs">
    <el-card>
      <template #header>
        <div class="logs__header">
          <span>📋 报警日志</span>
          <div class="logs__header-right">
            <el-tag size="small" type="info" effect="plain">
              共 {{ total }} 条记录
            </el-tag>
            <!-- 时间范围筛选 -->
            <el-date-picker
              v-model="dateRange"
              type="daterange"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              size="small"
              value-format="YYYY-MM-DD"
              style="width: 240px"
              @change="onDateRangeChange"
            />
            <!-- 级别筛选 -->
            <el-select v-model="filterLevel" placeholder="级别" size="small" clearable style="width:100px" @change="fetchLogs">
              <el-option label="全部" value="" />
              <el-option label="低" value="low" />
              <el-option label="中" value="medium" />
              <el-option label="高" value="high" />
            </el-select>
            <!-- 已读/未读筛选 -->
            <el-select v-model="filterRead" placeholder="状态" size="small" clearable style="width:100px" @change="fetchLogs">
              <el-option label="全部" value="" />
              <el-option label="未读" value="unread" />
              <el-option label="已读" value="read" />
            </el-select>
            <el-button size="small" :icon="Refresh" :loading="loading" @click="fetchLogs">
              刷新
            </el-button>
          </div>
        </div>
      </template>

      <!-- 加载中 -->
      <div v-if="loading" class="logs__loading">
        <el-skeleton :rows="5" animated />
      </div>

      <!-- 空状态 -->
      <el-empty v-else-if="events.length === 0" description="暂无报警日志">
        <template #extra>
          <div class="logs__empty-actions">
            <p style="margin-bottom:12px; color:#909399; font-size:13px;">
              暂无报警日志数据，可生成测试数据快速体验
            </p>
            <el-button type="primary" :loading="seeding" @click="seedLogs">
              <el-icon style="margin-right:4px"><Plus /></el-icon>
              生成测试数据
            </el-button>
          </div>
        </template>
      </el-empty>

      <!-- 表格 -->
      <el-table v-else :data="events" stripe style="width:100%" @row-click="handleRowClick">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column label="时间" width="170">
          <template #default="{ row }">
            {{ row.timestamp }}
          </template>
        </el-table-column>
        <el-table-column label="级别" width="80">
          <template #default="{ row }">
            <el-tag :type="levelTagType(row.level)" size="small" effect="dark">
              {{ levelLabel(row.level) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="置信度" width="90">
          <template #default="{ row }">
            <span :style="{ color: (row.confidence || 0) >= 0.7 ? '#f56c6c' : '#67c23a' }">
              {{ ((row.confidence || 0) * 100).toFixed(1) }}%
            </span>
          </template>
        </el-table-column>
        <el-table-column label="描述" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.description || '无描述' }}
          </template>
        </el-table-column>
        <el-table-column label="音频" width="120" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.audio_text || '无' }}
          </template>
        </el-table-column>
        <el-table-column label="视频" width="80" align="center">
          <template #default="{ row }">
            <el-button v-if="row.video_url" size="small" type="success" link @click.stop="playReplay(row)">
              ▶ 回放
            </el-button>
            <span v-else class="logs__no-video">-</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="row.is_read ? 'info' : 'warning'" size="small">
              {{ row.is_read ? '已读' : '未读' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center">
          <template #default="{ row }">
            <el-button v-if="!row.is_read" size="small" type="primary" link @click.stop="markRead(row.id)">
              标为已读
            </el-button>
            <el-button size="small" type="danger" link @click.stop="deleteLog(row.id)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div v-if="total > 0" class="logs__pagination">
        <el-pagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="total, prev, pager, next, jumper"
          small
          @current-change="fetchLogs"
        />
      </div>

      <!-- 音视频回放弹窗（使用 EventReplay 组件） -->
      <EventReplay
        :visible="replayVisible"
        :event="replayEvent"
        :video-url="replayVideoUrl"
        @update:visible="replayVisible = $event"
      />
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import axios from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Plus } from '@element-plus/icons-vue'
import EventReplay from '../components/EventReplay.vue'

const API_BASE = `http://${location.hostname}:8000`

const events = ref([])
const total = ref(0)
const loading = ref(false)
const seeding = ref(false)
const page = ref(1)
const pageSize = 20
const filterLevel = ref('')
const filterRead = ref('')
const dateRange = ref(null)

// 回放相关
const replayVisible = ref(false)
const replayEvent = ref(null)
const replayVideoUrl = ref('')

// ── 格式化 ──────────────────────────────────────────────

function levelTagType(level) {
  const map = { low: 'warning', medium: 'danger', high: 'danger' }
  return map[level] || 'info'
}

function levelLabel(level) {
  const map = { low: '低', medium: '中', high: '高' }
  return map[level] || level
}

// ── 数据获取 ───────────────────────────────────────────

async function fetchLogs() {
  loading.value = true
  try {
    const params = {
      limit: pageSize,
      offset: (page.value - 1) * pageSize,
    }
    if (filterLevel.value) {
      params.level = filterLevel.value
    }
    if (filterRead.value === 'read') {
      params.is_read = true
    } else if (filterRead.value === 'unread') {
      params.is_read = false
    }
    if (dateRange.value) {
      params.start_time = dateRange.value[0] + ' 00:00:00'
      params.end_time = dateRange.value[1] + ' 23:59:59'
    }
    const res = await axios.get(`${API_BASE}/api/logs`, { params })
    if (res.data && res.data.status === 'ok') {
      events.value = res.data.events || []
      total.value = res.data.total || 0
    }
  } catch (e) {
    ElMessage.error('获取日志失败: ' + (e.message || ''))
  } finally {
    loading.value = false
  }
}

// ── 日期范围变化 ───────────────────────────────────────

function onDateRangeChange() {
  page.value = 1
  fetchLogs()
}

// ── 生成测试数据 ───────────────────────────────────────

async function seedLogs() {
  seeding.value = true
  try {
    const res = await axios.post(`${API_BASE}/api/logs/seed?count=30`)
    if (res.data && res.data.status === 'ok') {
      ElMessage.success(res.data.message || '测试数据已生成')
      page.value = 1
      await fetchLogs()
    } else {
      ElMessage.error(res.data?.message || '生成失败')
    }
  } catch (e) {
    ElMessage.error('生成测试数据失败: ' + (e.message || ''))
  } finally {
    seeding.value = false
  }
}

// ── 标为已读 ───────────────────────────────────────────

async function markRead(id) {
  try {
    const res = await axios.post(`${API_BASE}/api/logs/${id}/read`)
    if (res.data && res.data.status === 'ok') {
      ElMessage.success('已标为已读')
      await fetchLogs()
    }
  } catch (e) {
    ElMessage.error('操作失败: ' + (e.message || ''))
  }
}

// ── 删除 ───────────────────────────────────────────────

async function deleteLog(id) {
  try {
    await ElMessageBox.confirm('确定删除该日志？', '确认')
    const res = await axios.delete(`${API_BASE}/api/logs/${id}`)
    if (res.data && res.data.status === 'ok') {
      ElMessage.success('已删除')
      await fetchLogs()
    }
  } catch (e) {
    if (e !== 'cancel') {
      ElMessage.error('删除失败: ' + (e.message || ''))
    }
  }
}

function handleRowClick() {
  // 预留：点击行展开详情
}

// ── 视频回放（使用 EventReplay 组件） ──────────────────

function playReplay(row) {
  replayEvent.value = { ...row }
  replayVideoUrl.value = row.video_url ? API_BASE + row.video_url : ''
  replayVisible.value = true
}

// ── 生命周期 ───────────────────────────────────────────

onMounted(() => {
  fetchLogs()
})
</script>

<style scoped>
.logs {
  padding: 16px;
}

.logs__header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.logs__header-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.logs__loading {
  padding: 20px;
}

.logs__no-video {
  color: #dcdfe6;
}

.logs__pagination {
  display: flex;
  justify-content: center;
  margin-top: 16px;
}
</style>
