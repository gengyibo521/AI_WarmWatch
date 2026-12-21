<template>
  <div class="pose-canvas" ref="containerRef">
    <!-- 视频画面 -->
    <img
      v-show="!!imageSrc"
      ref="imageRef"
      :src="imageSrc"
      class="pose-canvas__image"
      alt="实时监控画面"
      @load="onImageLoad"
    />
    <!-- 关键点叠加画布 -->
    <canvas
      ref="canvasRef"
      class="pose-canvas__overlay"
      :width="canvasWidth"
      :height="canvasHeight"
    />
    <!-- 无信号提示 -->
    <div v-if="!imageSrc" class="pose-canvas__placeholder">
      <slot name="placeholder">
        <div class="pose-canvas__no-signal">
          <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#999" stroke-width="1.5">
            <rect x="2" y="3" width="20" height="14" rx="2" />
            <path d="M8 21h8M12 17v4" />
            <line x1="8" y1="9" x2="16" y2="15" />
            <line x1="16" y1="9" x2="8" y2="15" />
          </svg>
          <p>等待视频信号…</p>
        </div>
      </slot>
    </div>
  </div>
</template>

<script>
// MediaPipe Pose 标准骨架连接 — 必须在 <script setup> 外定义，因为 defineProps 会被提升
const POSE_CONNECTIONS = [
  { from: 0, to: 1 }, { from: 1, to: 2 }, { from: 2, to: 3 },
  { from: 3, to: 7 }, { from: 0, to: 4 }, { from: 4, to: 5 },
  { from: 5, to: 6 }, { from: 6, to: 8 }, { from: 9, to: 10 },
  { from: 11, to: 12 }, { from: 11, to: 23 }, { from: 12, to: 24 },
  { from: 23, to: 24 }, { from: 23, to: 25 }, { from: 24, to: 26 },
  { from: 25, to: 27 }, { from: 26, to: 28 }, { from: 11, to: 13 },
  { from: 13, to: 15 }, { from: 15, to: 17 }, { from: 15, to: 19 },
  { from: 15, to: 21 }, { from: 17, to: 19 }, { from: 12, to: 14 },
  { from: 14, to: 16 }, { from: 16, to: 18 }, { from: 16, to: 20 },
  { from: 16, to: 22 }, { from: 18, to: 20 }, { from: 27, to: 29 },
  { from: 28, to: 30 }, { from: 29, to: 31 }, { from: 30, to: 32 },
  { from: 27, to: 31 }, { from: 28, to: 32 },
]
</script>

<script setup>
import { ref, watch, nextTick } from 'vue'

const props = defineProps({
  /** base64 JPEG 图像数据（不含 data: 前缀） */
  imageSrc: {
    type: String,
    default: '',
  },
  /** 姿态关键点数组 [{ x, y, visibility, label }] */
  landmarks: {
    type: Array,
    default: () => [],
  },
  /** 骨架连接线数组 [{ from, to }] */
  connections: {
    type: Array,
    default: () => POSE_CONNECTIONS,
  },
  /** 画布宽度 */
  canvasWidth: {
    type: Number,
    default: 640,
  },
  /** 画布高度 */
  canvasHeight: {
    type: Number,
    default: 480,
  },
})

const emit = defineEmits(['canvasReady'])

const containerRef = ref(null)
const imageRef = ref(null)
const canvasRef = ref(null)

/** 当图片加载完成时绘制关键点 */
function onImageLoad() {
  drawLandmarks()
}

/** 绘制关键点和骨架 */
function drawLandmarks() {
  const canvas = canvasRef.value
  if (!canvas) return

  const ctx = canvas.getContext('2d')
  if (!ctx) return

  // 清除画布
  ctx.clearRect(0, 0, canvas.width, canvas.height)

  if (!props.landmarks || props.landmarks.length === 0) return

  const w = canvas.width
  const h = canvas.height

  // ── 绘制骨架连接线 ──
  ctx.lineWidth = 2
  ctx.lineCap = 'round'

  for (const conn of props.connections) {
    const from = props.landmarks[conn.from]
    const to = props.landmarks[conn.to]
    if (!from || !to) continue
    if (from.visibility < 0.3 || to.visibility < 0.3) continue

    ctx.beginPath()
    ctx.moveTo(from.x * w, from.y * h)
    ctx.lineTo(to.x * w, to.y * h)
    ctx.strokeStyle = 'rgba(0, 255, 128, 0.6)'
    ctx.stroke()
  }

  // ── 绘制关键点 ──
  for (const lm of props.landmarks) {
    if (lm.visibility < 0.3) continue

    ctx.beginPath()
    ctx.arc(lm.x * w, lm.y * h, 3, 0, Math.PI * 2)
    ctx.fillStyle = lm.visibility > 0.7
      ? 'rgba(0, 255, 128, 0.9)'
      : 'rgba(255, 200, 0, 0.7)'
    ctx.fill()
  }
}

/** 监听 landmarks 变化自动重绘 */
watch(
  () => props.landmarks,
  () => {
    nextTick(drawLandmarks)
  },
  { deep: true },
)

/** 监听 imageSrc 变化 */
watch(
  () => props.imageSrc,
  () => {
    nextTick(drawLandmarks)
  },
)

defineExpose({
  drawLandmarks,
})
</script>

<style scoped>
.pose-canvas {
  position: relative;
  width: 100%;
  aspect-ratio: 4 / 3;
  background: #1a1a1a;
  border-radius: 8px;
  overflow: hidden;
}

.pose-canvas__image {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.pose-canvas__overlay {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.pose-canvas__placeholder {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.pose-canvas__no-signal {
  text-align: center;
  color: #999;
}

.pose-canvas__no-signal p {
  margin-top: 12px;
  font-size: 14px;
}
</style>
