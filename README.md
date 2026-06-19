# OCR扫描工具 Web版

基于 PaddleOCR-VL 的前后端分离 Web 应用，支持手机/浏览器访问，实现图片上传、PDF导入、OCR识别、结果渲染（含数学公式）、多格式导出、历史记录管理、管理员后台等功能。

## 功能特性

### 用户端

- 用户注册/登录（邀请码机制）
- 修改密码（用户名下拉菜单）
- 图片批量上传（JPG/PNG/BMP/WebP/TIFF）
- PDF 导入（自动渲染为图片，逐页识别）
- OCR 文字识别（基于 PaddleOCR-VL 视觉语言模型）
- 识别结果实时进度展示（轮询 + 进度百分比）
- 结果渲染：Markdown 标题、粗斜体、表格、图片、**LaTeX 数学公式（KaTeX 渲染）**
- 单页下载（Markdown / HTML / JSON / Word）
- 整合下载（多结果合并打包 ZIP）
- 文件预览 + 旋转、拖拽排序、单独重试失败项
- 识别历史记录：展开查看、图片预览、批量/单个删除、多格式导出

### 管理员端
- 用户管理：搜索、角色变更（管理员↔普通用户）、启用/禁用、删除
- 识别任务管理：按用户名搜索、展开查看任务内结果、批量/单个删除（级联删除结果）
- 识别结果管理：按用户名搜索、批量/单个删除
- 邀请码管理：生成、启用/禁用、删除
- 系统统计面板

## 技术栈

### 后端
| 组件 | 技术 |
|------|------|
| Web 框架 | FastAPI |
| ORM | SQLAlchemy |
| 数据库 | SQLite |
| 认证 | JWT (bcrypt + python-jose) |
| OCR 引擎 | PaddleOCR-VL (via llama-cpp-server) |
| PDF 渲染 | pypdfium2 (200 DPI) |
| Word 导出 | pandoc (HTML→DOCX) |
| 公式渲染 | KaTeX (CDN，前端) |

### 前端
| 组件 | 技术 |
|------|------|
| 框架 | Vue 3 |
| UI 组件库 | Vant 4 |
| 状态管理 | Pinia |
| HTTP 客户端 | Axios |
| 构建工具 | Vite |
| 路由 | Vue Router (keep-alive 缓存主页状态) |
| 公式渲染 | KaTeX auto-render (CDN) |

## 项目结构

```
OCR扫描工具服务器/
├── backend/                     # 后端服务
│   ├── main.py                 # 应用入口、启动事件、迁移、默认管理员
│   ├── config.py               # 配置文件（Pydantic Settings）
│   ├── database.py             # 数据库配置、init_db、自动迁移
│   ├── models/                 # 数据模型
│   │   ├── user.py             # 用户模型
│   │   ├── task.py             # OCR任务模型（含软删除）
│   │   ├── result.py           # OCR结果模型
│   │   └── invitation_code.py  # 邀请码模型
│   ├── schemas/                # Pydantic 请求/响应模型
│   │   ├── user.py             # 用户认证相关
│   │   ├── task.py             # 任务相关 + BatchIds
│   │   └── result.py           # 结果 + 导出相关
│   ├── routers/                # API 路由
│   │   ├── auth.py             # 认证：注册/登录/个人信息/密码修改/用户管理
│   │   ├── upload.py           # 文件上传（图片+PDF）
│   │   ├── ocr.py              # OCR任务：提交/重试/轮询/任务列表/删除(软)/WebSocket
│   │   ├── export.py           # 导出下载：单页/合并ZIP
│   │   ├── admin.py            # 管理后台：任务/结果/统计/批量删除
│   │   └── invitation_codes.py # 邀请码管理
│   ├── services/               # 业务逻辑
│   │   ├── ocr_service.py      # PaddleOCRVL 封装、ExportService（Markdown→HTML）
│   │   └── pdf_service.py      # PDF 页面渲染服务
│   ├── utils/                  # 工具函数
│   │   └── security.py         # JWT 认证、密码哈希、权限依赖
│   ├── mcp_tools/              # MCP 服务器工具模块（被 mcp_server.py 加载）
│   │   ├── _helpers.py         # 共享辅助：service user、文件复制等
│   │   ├── export_pipeline.py  # 复用 ExportService 的清洗/导出管道
│   │   ├── tools_status.py     # ocr_status / get_result / list_* 工具
│   │   ├── tools_ocr.py        # recognize_file / recognize_bytes / retry_result
│   │   └── tools_export.py     # export_markdown/html/json/word/zip
│   ├── mcp_server.py           # MCP 服务器入口（python -m mcp_server）
│   ├── assets/                 # 静态资源（pandoc reference.docx 等）
│   ├── uploads/                # 上传文件存储
│   └── exports/                # 导出文件存储
│
├── frontend/                   # 前端应用
│   ├── index.html              # 入口（KaTeX CDN 加载）
│   ├── src/
│   │   ├── App.vue             # 根组件（keep-alive 缓存主页）
│   │   ├── views/              # 页面组件
│   │   │   ├── Login.vue       # 登录页
│   │   │   ├── Register.vue    # 注册页（邀请码）
│   │   │   ├── Home.vue        # 主页（三栏布局：文件列表/预览/结果）
│   │   │   ├── History.vue     # 识别历史（展开/导出/删除/批量操作）
│   │   │   ├── Admin.vue       # 管理后台（5个标签页）
│   │   │   └── Result.vue      # 结果详情页
│   │   ├── stores/             # Pinia 状态管理
│   │   │   ├── user.js         # 用户认证状态
│   │   │   └── ocr.js          # OCR 数据缓存 + API 代理
│   │   ├── api/                # Axios 实例（拦截器、错误处理）
│   │   │   └── index.js
│   │   └── router/             # 路由配置（导航守卫）
│   │       └── index.js
│   └── package.json
│
├── start_backend.bat           # 启动后端脚本
├── start_frontend.bat          # 启动前端脚本
├── start_all.bat               # 一键启动脚本
├── start_mcp.bat               # 启动 MCP 服务器脚本（stdio/HTTP）
├── start_mcp.sh                # Linux/Mac 启动 MCP 服务器
└── README.md
```

## 快速开始

### 前置条件

1. 安装最新的anaconda，官网地址：[Download Success | Anaconda](https://www.anaconda.com/download/success?reg=skipped)

2. 安装**Node.js 18+**，官网地址：[Node.js — 让 JavaScript 无处不在 - Node.js 运行环境](https://node.org.cn/en)

3. 安装 **pandoc**（Word 导出依赖），官网地址：[Pandoc - Installing pandoc](https://pandoc.org/installing.html)，安装后重启终端确保 `pandoc --version` 可执行。

4. 更新英伟达显卡驱动到最新版本。

5. 安装codatoolkit, 官网地址：[CUDA Toolkit 13.2 Update 1 Downloads | NVIDIA Developer](https://developer.nvidia.com/cuda-downloads)，具体安装版本可以通过在cmd命令行输入 `nvidia-smi` 来查看，确保安装的ToolKit版本小于等于下图红框的版本即可，安装完成后可以通过cmd命令行输入`nvcc -V`来查看安装的版本。

   ![aaaa](./assets/aaaa.png)

6. 下载PaddleOCR模型包以及llamacpp整合包并**解压**到工程目录（通过网盘分享的文件：paddleOCR-Model.zip
   链接: https://pan.baidu.com/s/1jFUzj_ORduF_UbbkTnbk7A?pwd=4tr4 提取码: 4tr4 
   
7. 点击运行整合包里的`startPaddleOCR.bat` 出现下图所示的`found 1 CUDA devices`代表英伟达显卡被正常识别，也可以通过任务管理器查看英伟达显卡显存的占用情况来确认独立显卡是否被正常识别，否则重新按照步骤3步骤4检查驱动安装情况。

![image-20260510210645469](./assets/image-20260510210645469.png)

### 启动OCR服务（Windows）

1、首先运行`setup_env.bat`，脚本会自动检测anaconda安装环境并安装所有依赖库（建议挂梯子或者切换国内源） ，如果脚本检测不到anaconda安装环境会提示用户手动输入anaconda的安装路径。

2、点击`start_all.bat`运行前后端服务，

后端运行在 http://localhost:8080（默认端口；如需改回 8000，在 `backend/.env` 设置 `PORT=8000`）

前端运行在 http://localhost:5173 , 浏览器输入该地址就能访问，默认用户名`mjsk`  默认密码`mjsk`

![image-20260510212441948](./assets/image-20260510212441948.png)

3、登录后主界面如下图：

- 右侧窗口显示当前上传的文件（支持图片和pdf）。
- 中间窗口显示图片预览效果（可以点击右上角的左旋和右旋来调整图片角度）。
- 左侧窗口显示识别后的预览效果，支持整合下载（将所有文件拼合在一起）和单页下载为 markdown、html、json、word 格式。

![image-20260510212712026](./assets/image-20260510212712026.png)

4、管理员账号支持后台管理，点击`管理后台`按钮即可进入后台管理界面，支持用户管理、识别任务管理、以及邀请码管理和统计。注册新用户需要管理员生成邀请码。

![2026-05-10-212046](./assets/2026-05-10-212046.png)

![2026-05-10-212047](./assets/2026-05-10-212047.png)

### 方式三：Docker 部署（暂未测试）

```bash
docker-compose up -d
```

## 访问地址

| 地址 | 说明 |
|------|------|
| http://localhost:5173 | 前端页面 |
| http://localhost:8080 | 后端 API |
| http://localhost:8080/docs | API 文档（Swagger） |
| http://localhost:7950 | OCR 推理服务 |

**手机访问**：确保手机和电脑在同一局域网，使用电脑 IP 访问 `http://<电脑IP>:5173`。

## API 接口

### 认证
| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| POST | `/api/auth/register` | 用户注册（需邀请码） | 公开 |
| POST | `/api/auth/login` | 用户登录 | 公开 |
| GET | `/api/auth/me` | 获取当前用户信息 | 登录 |
| PUT | `/api/auth/me/password` | 修改密码（需旧密码） | 登录 |
| GET | `/api/auth/users` | 用户列表 | 管理员 |
| PUT | `/api/auth/users/{id}/role` | 变更用户角色 | 管理员 |
| PUT | `/api/auth/users/{id}/status` | 启用/禁用用户 | 管理员 |
| DELETE | `/api/auth/users/{id}` | 删除用户 | 管理员 |

### 文件上传
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/upload/images` | 上传图片/PDF（PDF自动渲染为图片） |
| GET | `/api/upload/images` | 获取待识别的已上传图片 |
| DELETE | `/api/upload/images/{id}` | 删除已上传图片 |

### OCR 识别
| 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|
| POST | `/api/ocr/recognize` | 提交识别任务 | 登录 |
| POST | `/api/ocr/retry` | 重试失败项 | 登录 |
| GET | `/api/ocr/tasks` | 任务列表（隐藏软删除） | 登录 |
| GET | `/api/ocr/tasks/{id}` | 任务详情 | 登录 |
| DELETE | `/api/ocr/tasks/{id}` | 删除任务（软删除，管理员仍可查看） | 登录 |
| POST | `/api/ocr/tasks/batch-delete` | 批量软删除任务 | 登录 |
| GET | `/api/ocr/results` | 已完成结果列表 | 登录 |
| GET | `/api/ocr/results/all` | 所有结果（含失败） | 登录 |
| GET | `/api/ocr/results/{id}` | 单个结果详情 | 登录 |
| DELETE | `/api/ocr/results/{id}` | 删除单个结果 | 登录 |
| WS | `/api/ocr/ws/{user_id}` | WebSocket 进度推送 | 登录 |

### 导出下载
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/export/download` | 导出单页/多结果（MD/JSON/HTML/Word） |
| POST | `/api/export/merge` | 整合下载（合并结果+图片打包 ZIP） |

### 管理后台
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/admin/tasks` | 所有用户任务（含用户名，可按用户搜索） |
| GET | `/api/admin/tasks/{id}/results` | 任务内结果列表（展开查看） |
| DELETE | `/api/admin/tasks/{id}` | 删除任务（硬删除，级联删除结果） |
| POST | `/api/admin/tasks/batch-delete` | 批量删除任务 |
| GET | `/api/admin/results` | 所有用户结果（可按用户搜索） |
| DELETE | `/api/admin/results/{id}` | 删除单个结果 |
| POST | `/api/admin/results/batch-delete` | 批量删除结果 |
| GET | `/api/admin/stats` | 系统统计（用户数/任务数/结果数） |
| POST/GET/DELETE | `/api/admin/invitation-codes/` | 邀请码 CRUD |

## 配置说明

### 环境变量（`backend/.env`）

```env
# JWT 密钥（生产环境必须修改为随机字符串）
SECRET_KEY=your-secret-key-change-in-production

# OCR 推理服务地址
OCR_SERVER_URL=http://127.0.0.1:7950/v1

# CORS 允许的来源（多前端地址）
CORS_ORIGINS=["http://localhost:5173","http://localhost:3000"]
```

### 默认管理员

首次启动自动创建：用户名 `mjsk`，密码通过 `backend/.env` 的 `SECRET_KEY` 环境变量配置。

## 架构设计要点

### 软删除机制
用户删除历史记录时，仅设置 `deleted_at` 时间戳，数据不从数据库移除。管理员仍可查看所有数据（含已删除），保证审计追溯能力。管理员删除时执行硬删除，级联移除关联结果。

### 公式渲染管线
1. PaddleOCR 输出 `$...$` / `$$...$$` 格式的 LaTeX 公式
2. 前端 `renderHtml()` 和后端 `_md_to_html()` 转换为 KaTeX 定界符 `\(...\)` / `\[...\]`
3. 前端 `renderMathInElement()` 调用 KaTeX auto-render 渲染为 SVG/HTML 数学公式
4. 后端 HTML 导出直接输出 KaTeX 可渲染的定界符格式
5. Word (.docx) 导出通过 pandoc HTML→DOCX 转换，公式、表格、图片均由 pandoc 原生支持
| pandoc | Markdown→HTML→DOCX 转换 (Word 导出) |

### 线程安全
- OCR 管道初始化使用 `threading.Lock` 双重检查，防止多线程并行初始化导致 GPU 资源竞争
- `ThreadPoolExecutor(max_workers=1)` 确保 GPU 推理串行执行
- 应用关闭时调用 `executor.shutdown(wait=True)` 等待当前任务完成

### Keep-Alive 缓存
主页组件通过 `<keep-alive>` 缓存，切换历史记录/管理后台后返回时保留文件列表、识别结果等状态，无需重新加载。

## 数据流

```
用户上传文件 → 存储到 uploads/{user_id}/
  ├── 图片：直接存储
  └── PDF：pypdfium2 逐页渲染为 PNG

前端提交识别 → POST /api/ocr/recognize
  ├── 创建 OCRTask + 关联 OCRResult
  ├── ThreadPoolExecutor 异步执行 OCR
  ├── PaddleOCRVL 调用 llama-server 推理
  └── 结果存入 markdown_text / json_data 字段

前端轮询进度 → GET /api/ocr/tasks/{id}
  └── 任务完成 → 加载结果 → renderHtml() → renderMathInElement()

用户导出 → POST /api/export/download 或 /merge
  └── ExportService 生成 Markdown/HTML/JSON → FileResponse 或 ZIP
```

## 常见问题

### 1. OCR 识别失败
检查 llama-server 是否运行：
```bash
curl http://localhost:7950/v1/models
```

### 2. PDF 识别异常
确保已安装 `pypdfium2`：
```bash
pip install pypdfium2
```

### 3. GPU 初始化失败
检查 `start_backend.bat` 中 Conda 环境是否正确，确保 `paddlepaddle-gpu` 版本匹配 CUDA 版本。

### 4. 数据库重置
删除 `backend/ocr_web.db` 后重启后端，自动重建数据库。

### 5. 公式不渲染
确保 KaTeX CDN 可访问（需网络），或下载到本地 `frontend/public/` 目录并修改 `index.html` 引用路径。

### 6. SQLite 并发写失败
启动时已自动启用 **SQLite WAL 模式 + 30 秒 busy_timeout**，跨进程并发读写无需担心。启动日志应显示：

```
DB mode:     SQLite wal (concurrent-safe)
```

如确认出现 `database is locked`，运行验证脚本（需 30 秒）：

```bash
cd backend
python tests/test_concurrent_db.py
```

预期输出 `[PASS] No database lock errors. WAL mode is working correctly.`

手动检查当前 journal_mode：

```python
python -c "from database import init_db, get_journal_mode; init_db(); print(get_journal_mode())"
# 期望输出: wal
```

### 7. 后端启动报 `[Errno 13] bind on ('0.0.0.0', 8000)` 失败
后端默认端口 `8080`（因 `8000` 常被其他服务占用）。如需改回 8000：

```env
# backend/.env
PORT=8000
```

同时改 `frontend/vite.config.js` 的 proxy target 为 `http://localhost:8000`。

**若 8000 已被未知 `Manager.exe`/`ManagerService.exe`（无 Path、SessionId=0）进程占用**：这是恶意软件/挖矿木马伪装，**不要直接 kill**（会立即被父进程重启）。建议：
1. 立即用杀毒软件全盘扫描
2. 检查启动项 `msconfig` / 任务计划程序
3. 改用其他端口启动 OCR 工具（推荐）

## MCP 服务器（Model Context Protocol）

本项目内置本地 MCP 服务器，让 Claude Desktop / VSCode / Cursor 等 MCP 客户端能直接调用 OCR 识别和多格式导出能力。LLM 可在对话中触发"识别图片 → 转换格式 → 保存"等完整工作流。

### 启动

`start_mcp.bat`（Windows）会自动激活 Anaconda 环境并启动 stdio 模式的 MCP 服务器：

```bat
start_mcp.bat
```

也可以直接运行：

```bash
cd backend
python -m mcp_server            # stdio 模式（默认，Claude Desktop / VSCode / Cursor 用）
python -m mcp_server --http     # HTTP 模式（远程/多客户端用，监听 127.0.0.1:8001）
python -m mcp_server --verbose  # 调试模式
```

首次启动会自动创建 `mcp_service` 用户（密码随机生成并打印到日志），后续可在 `backend/.env` 中通过 `MCP_PASSWORD` 固化：

```env
# MCP (Model Context Protocol) server
MCP_USERNAME=mcp_service
MCP_PASSWORD=                # 留空时启动时自动生成
MCP_HTTP_HOST=127.0.0.1
MCP_HTTP_PORT=8001
```

### 客户端配置

#### Claude Desktop

编辑 `claude_desktop_config.json`（macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`，Windows: `%APPDATA%\Claude\claude_desktop_config.json`）：

```json
{
  "mcpServers": {
    "ocr-web": {
      "command": "python",
      "args": ["-m", "mcp_server"],
      "cwd": "<项目根>/backend"
    }
  }
}
```

#### VSCode Copilot Chat

编辑 `.vscode/settings.json`：

```json
{
  "mcp.servers": {
    "ocr-web": {
      "command": "python",
      "args": ["-m", "mcp_server"],
      "cwd": "<项目根>/backend"
    }
  }
}
```

#### Cursor

`Settings → MCP → Add new MCP server`，名称 `ocr-web`，命令 `python -m mcp_server`，cwd 设为项目 `backend` 目录。

#### HTTP 模式（远程访问）

```bash
python -m mcp_server --http --host 127.0.0.1 --port 8001
```

远端客户端配置：

```json
{
  "mcpServers": {
    "ocr-web": {
      "url": "http://<服务器IP>:8001/mcp"
    }
  }
}
```

### 工具列表（12 个）

| 工具 | 类别 | 说明 |
|------|------|------|
| `ocr_status` | 状态 | 检查 llama-cpp-server 是否在线 |
| `get_result` | 读取 | 获取单条 OCR 完整结果（markdown + json） |
| `list_recent_results` | 读取 | 列出最近识别结果（默认 20 条） |
| `list_recent_tasks` | 读取 | 列出最近 OCR 任务（默认 10 条） |
| `recognize_file` | 识别 | 对本地文件路径执行 OCR（图片或 PDF） |
| `recognize_bytes` | 识别 | 对 base64 编码的字节执行 OCR（适合无文件系统的客户端） |
| `retry_result` | 识别 | 重新执行失败的 OCR |
| `export_markdown` | 导出 | 导出为 `.md` |
| `export_html` | 导出 | 导出为 `.html`（带 KaTeX CDN） |
| `export_json` | 导出 | 导出为 `.json`（含结构化数据） |
| `export_word` | 导出 | 导出为 `.docx`（通过 pandoc） |
| `export_zip` | 导出 | 多结果合并打包 ZIP |

### 工作流示例

**典型对话场景**：让 LLM 识别一张电路图并导出为 Word：

1. 用户："识别图片 `D:/test/circuit.png` 并保存为 Word"
2. LLM：先调用 `ocr_status` 确认服务在线 → `recognize_file(file_path="D:/test/circuit.png")` → 拿到 `result_id` → `export_word(result_ids=[123], save_path="D:/test/circuit.docx")`
3. LLM：告知用户文件已保存

### 安全说明

- MCP 服务器以**专用服务账号**（`mcp_service`）运行，`role="user"`，无管理员权限
- 所有工具调用都限制在该用户的数据范围内
- stdio 模式：MCP 客户端与服务器同机运行，无网络暴露
- HTTP 模式：默认绑定 `127.0.0.1`，**不**对外暴露
- 文件路径由 MCP 客户端决定；MCP 客户端通常有自身的路径沙箱机制

## 许可证

MIT License
