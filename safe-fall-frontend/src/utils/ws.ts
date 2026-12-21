/**
 * 暖守 · WebSocket 实时连接封装
 * ============================
 * 提供与后端 /ws/realtime 端点的连接管理、帧接收、状态更新、报警推送。
 */

export type DetectionState = 'normal' | 'suspicious' | 'fallen'

export interface FrameMessage {
  type: 'frame'
  data: string       // base64 JPEG
  timestamp: number
}

export interface StatusMessage {
  type: 'status'
  state: DetectionState
  confidence: number
  timestamp: number
}

export interface AlertMessage {
  type: 'alert'
  level: 'low' | 'medium' | 'high'
  message: string
  timestamp: number
}

export interface JudgementMessage {
  type: 'judgement'
  is_fall: boolean
  confidence: number
  urgency: 'low' | 'medium' | 'high'
  description: string
  audio_text: string
  elapsed_sec: number
  event_id: string
  timestamp: number
}

export type WSMessage = FrameMessage | StatusMessage | AlertMessage | JudgementMessage

export type MessageHandler = (msg: WSMessage) => void

export interface WSOptions {
  /** 后端主机地址，默认使用当前页面 hostname */
  host?: string
  /** 后端端口，默认 8000 */
  port?: number
  /** 自动重连间隔（毫秒），默认 3000ms */
  reconnectInterval?: number
  /** 最大重连次数，默认 10 */
  maxReconnects?: number
}

/**
 * WebSocket 实时连接客户端
 *
 * @example
 * ```ts
 * const client = new WSClient({ onMessage: (msg) => console.log(msg) })
 * client.connect()
 * ```
 */
export class WSClient {
  private ws: WebSocket | null = null
  private url: string
  private reconnectInterval: number
  private maxReconnects: number
  private reconnectCount = 0
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null
  private _connected = false
  private handlers: Set<MessageHandler> = new Set()
  private host: string
  private port: number

  constructor(options: WSOptions = {}) {
    this.host = options.host ?? location.hostname
    this.port = options.port ?? 8000
    this.url = `ws://${this.host}:${this.port}/ws/realtime`
    this.reconnectInterval = options.reconnectInterval ?? 3000
    this.maxReconnects = options.maxReconnects ?? 10
  }

  // ── 连接管理 ────────────────────────────────────────────────

  /** 建立 WebSocket 连接 */
  connect(): void {
    if (this.ws?.readyState === WebSocket.OPEN) return

    this.ws = new WebSocket(this.url)

    this.ws.onopen = () => {
      this._connected = true
      this.reconnectCount = 0
      console.log('[WS] 已连接', this.url)
    }

    this.ws.onclose = (event) => {
      this._connected = false
      console.log('[WS] 连接关闭', event.code, event.reason)
      this.scheduleReconnect()
    }

    this.ws.onerror = (error) => {
      console.error('[WS] 连接错误', error)
    }

    this.ws.onmessage = (event) => {
      try {
        const msg: WSMessage = JSON.parse(event.data)
        this.dispatch(msg)
      } catch (e) {
        console.warn('[WS] 消息解析失败', e)
      }
    }
  }

  /** 断开 WebSocket 连接 */
  disconnect(): void {
    this.cancelReconnect()
    this.reconnectCount = this.maxReconnects // 禁止自动重连
    if (this.ws) {
      this.ws.onclose = null // 阻止触发重连
      this.ws.close()
      this.ws = null
    }
    this._connected = false
  }

  // ── 消息发送 ────────────────────────────────────────────────

  /** 发送 JSON 消息 */
  send(action: string, payload: Record<string, unknown> = {}): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      console.warn('[WS] 未连接，无法发送消息')
      return
    }
    this.ws.send(JSON.stringify({ action, ...payload }))
  }

  /** 发送 ping（心跳） */
  ping(): void {
    this.send('ping')
  }

  /** 请求手动获取单帧 */
  requestFrame(): void {
    this.send('get_frame')
  }

  /** 请求当前状态 */
  requestStatus(): void {
    this.send('get_status')
  }

  // ── 事件订阅 ────────────────────────────────────────────────

  /** 注册消息处理函数 */
  onMessage(handler: MessageHandler): () => void {
    this.handlers.add(handler)
    // 返回取消订阅函数
    return () => {
      this.handlers.delete(handler)
    }
  }

  /** 移除消息处理函数 */
  offMessage(handler: MessageHandler): void {
    this.handlers.delete(handler)
  }

  // ── 属性 ────────────────────────────────────────────────────

  /** 是否已连接 */
  get connected(): boolean {
    return this._connected && this.ws?.readyState === WebSocket.OPEN
  }

  // ── 内部方法 ────────────────────────────────────────────────

  private dispatch(msg: WSMessage): void {
    for (const handler of this.handlers) {
      try {
        handler(msg)
      } catch (e) {
        console.error('[WS] 处理器异常', e)
      }
    }
  }

  private scheduleReconnect(): void {
    if (this.reconnectCount >= this.maxReconnects) {
      console.warn('[WS] 已达最大重连次数，停止重连')
      return
    }
    this.cancelReconnect()
    this.reconnectCount++
    console.log(`[WS] 将在 ${this.reconnectInterval}ms 后重连 (${this.reconnectCount}/${this.maxReconnects})`)
    this.reconnectTimer = setTimeout(() => {
      this.connect()
    }, this.reconnectInterval)
  }

  private cancelReconnect(): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }
  }
}

/** 创建默认单例 */
let defaultClient: WSClient | null = null

/**
 * 获取默认 WebSocket 客户端（单例）
 */
export function getWSClient(options?: WSOptions): WSClient {
  if (!defaultClient) {
    defaultClient = new WSClient(options)
  }
  return defaultClient
}

/**
 * 连接并订阅消息（便捷函数）
 */
export function connectAndSubscribe(
  onMessage: MessageHandler,
  options?: WSOptions,
): WSClient {
  const client = getWSClient(options)
  client.onMessage(onMessage)
  client.connect()
  return client
}
