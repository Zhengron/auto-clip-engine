# Auto Clip Engine

> 面向短视频批量制作的**自动化剪辑引擎、画质/音频质检管线与 Web 运营平台参考实现**。

本项目提纯自实际短视频自动化生产实践，包含基于 Python + FFmpeg 的确定性剪辑与排版引擎、视觉/帧级质检门禁（QA Gates）、TTS 语音代理接入以及一套前后端分离的 Docker 化 Web 任务控制台。

---

## 核心模块

| 目录 | 技术栈 | 核心能力 |
| :--- | :--- | :--- |
| `engine/` | Python + FFmpeg | 自动化视频剪辑主控管线：素材编目、语义文案规划、模板 Schema 解析、动态排版渲染、人脸模糊脱敏、参考片复刻（`reference_replica.py`）、剪映草稿导出与终帧质检 |
| `engine/extras/` | Python | 扩展音视频后处理模块：背景音混音（`audio_mix.py`）、画面调色（`post_look.py`）、音效叠加（`sfx.py`）、素材质量分级（`grade_materials.py`）与 QA 门禁（`qa_gates.py`） |
| `web-platform/` | Vue 3 + TypeScript + FastAPI + Docker | 任务管理、素材面板与流水线调度 Web 控制台原型 |

---

## 核心特性

- **确定性模板驱动剪辑**：通过 `template_schema.py` 与 `creative_plan.py` 将文案结构、镜头时长、转场与字幕样式解耦，支持多模板批量产出。
- **自动化视觉与音频质检**：内置终帧检测（`final_frame_qa.py`）、素材筛选（`material_candidates.py`）和阶段性策略测试，减少人工逐条抽检成本。
- **可插拔 TTS 与本地模型代理**：支持 Edge-TTS、离线 TTS 及 OpenAI 兼容格式的本地语音合成代理服务。
- **开箱即用的 Web 控制台**：`web-platform/` 提供完整的 `docker-compose.yml`、FastAPI 后端与 Vue 3 前端脚手架。

---

## 快速开始

### 1. 剪辑引擎（Python）

需要 Python 3.10+ 与本机 `ffmpeg`（字体文件不随仓库分发，请在配置中指定系统自带或开源中文字体路径，例如 Noto Sans SC / 思源黑体）。

```bash
git clone https://github.com/Zhengron/auto-clip-engine.git
cd auto-clip-engine/engine
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements_edge_tts.txt
```

### 2. Web 平台原型（Docker）

```bash
cd web-platform/ai-ops-web
docker compose up --build
```

---

## 开源许可与声明

- 本仓库为**纯通用技术框架代码**，不包含任何业务素材、商业字体、二进制运行时或第三方专有资产。
- 源码采用 [MIT License](LICENSE) 开源。
