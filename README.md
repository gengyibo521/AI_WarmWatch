# 暖守 · AI 跌倒监测系统

基于 FastAPI、Vue 3、MediaPipe 与通义千问的跌倒监测原型，面向老人看护等场景。

## 主要功能

- 实时摄像头画面、人体姿态关键点和检测状态展示。
- 根据髋部垂直速度与身高变化进行跌倒初筛，保存疑似事件片段，再调用 Qwen 多模态模型辅助判断。
- 事件分级、历史记录、片段回放及已读状态管理。
- 上传视频分析、检测阈值和告警设置、系统状态及硬件接入接口。
- 分级告警：日志记录及钉钉/企业微信 Webhook；电话和短信仅预留接口。

## 目录与技术栈

- `backend/`：FastAPI、OpenCV、MediaPipe、PyAudio、SQLite、HTTP/WebSocket。
- `safe-fall-frontend/`：Vue 3、Vite、Element Plus。
- `开发文档/`：架构说明与阶段开发资料。

## 运行

建议使用 Python 3.10，Node.js 版本请参考前端依赖要求。需要摄像头、麦克风和 FFmpeg；PyAudio 安装可能需要系统音频依赖。

```bash
pip install -r backend/requirements.txt
```

为后端进程设置环境变量：

- `DASHSCOPE_API_KEY`：通义千问 API 密钥。本上传副本已将源码中的固定密钥替换为环境变量读取。
- `FFMPEG_PATH`：本机 FFmpeg 可执行文件路径。原代码的默认路径为开发者的 Windows 本机路径，请按实际安装覆盖。

环境变量须由终端或 IDE 注入，项目不会自动加载根目录 `.env`。当前模型默认值为 `qwen-omni-turbo`，与部分历史文档中的模型名称不同；实际可用性取决于云服务支持和账户权限。

后端必须在 `backend/` 下启动：

```bash
cd backend
uvicorn main:app --host 127.0.0.1 --port 8000
```

前端在另一个终端启动：

```bash
cd safe-fall-frontend
npm ci
npm run dev
```

前端默认端口为 3000，通过代理访问后端 `/api` 和 `/ws`。

SQLite 数据库及表会自动初始化。实时数据库路径为 `backend/data_management/data/warmwatch.db`。检测与告警配置保存在本地数据库，可通过设置页面管理；告警配置变更后建议重启后端。使用环境变量配置模型密钥可确保当前 `QwenClient()` 初始化路径读取到密钥。

## 上传说明与实现边界

本仓库为当前本地项目的独立干净副本，不含旧 Git 历史、API 密钥、本地数据库、监控片段、上传视频、报警日志、依赖或缓存。原项目保留不变。

该项目为辅助监测原型，检测结果需要人工核实。电话/短信告警尚未接入；当前对讲处理为音频回环演示，不能视为完整的远程通话系统。摄像头、硬件连接、云模型调用及告警发送均未在本次上传中实际验证。上传副本中的 Python 文件已完成语法检查。
