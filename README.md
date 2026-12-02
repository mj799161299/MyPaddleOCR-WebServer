# OCR 扫描工具 Web 版

> 基于 PaddleOCR-VL 的 Web 应用：上传图片/PDF → OCR 识别（带 LaTeX 公式）→ 多格式导出 → 配套 MCP 服务器让 Claude / Cursor / OpenCode 直接调用。

## 目录

- [5 分钟快速开始](#5-分钟快速开始)
- [首次启动验证清单](#首次启动验证清单)
- [默认账号与登录](#默认账号与登录)
- [配置说明（.env）](#配置说明-env)
- [MCP 集成（Claude / Cursor / OpenCode）](#mcp-集成)
- [API 接口速查](#api-接口速查)
- [常见问题（踩坑速查）](#常见问题踩坑速查)
- [故障排查工具](#故障排查工具)
- [如何重置](#如何重置)
- [架构说明](#架构说明)
- [许可证](#许可证)

---

## 5 分钟快速开始

### 前置依赖（一次性安装）

| 依赖 | 说明 | 验证命令 |
|------|------|----------|
| **Anaconda** | Python 环境 | `conda --version` |
| **Node.js 18+** | 前端构建 | `node --version` |
| **pandoc** | Word 导出 | `pandoc --version` |
| **NVIDIA 驱动 + CUDA Toolkit** | GPU 推理 | `nvidia-smi` + `nvcc -V`（CUDA 版本 ≤ `nvidia-smi` 显示的版本）|

> ⚠️ **不要用 PowerShell 编辑 `.bat` 文件**——LF-only 换行 + UTF-8 BOM 会让 cmd 报错。推荐用 Notepad++ / VSCode，编码选 **UTF-8 无 BOM**，换行选 **CRLF**。本项目所有 .bat 已经是这个格式。

### 启动步骤

```powershell
# 1. 拉模型和推理包（一次性）
#    从网盘下载 paddleOCR-Model.zip，解压到工程根目录
#    链接: https://pan.baidu.com/s/1jFUzj_ORduF_UbbkTnbk7A?pwd=4tr4
#    解压后会有 paddleOCR-Model/ 文件夹，含 startPaddleOCR.bat

# 2. 启动 OCR 推理服务（独立窗口，留着别关）
cd paddleOCR-Model
.\startPaddleOCR.bat
#    看到 "found 1 CUDA devices" 即可（nvidia-smi 应能看到显存占用）

# 3. 安装 Python + Node 依赖（一次性，~5-10 min）
cd ..  # 回项目根目录
.\setup_env.bat
#    自动检测 Anaconda，创建 PaddleOCR-Server conda env，安装所有 Python 包
#    然后自动 npm install
#    若提示找不到 anaconda，手动输入安装路径（如 D:\SOFTWARE\Anaconda）

# 4. 启动 Web 服务
.\start_all.bat
#    弹出两个窗口：后端 + 前端
#    后端默认监听 http://localhost:8000
#    前端默认监听 http://localhost:5173

# 5. 浏览器打开
#    http://localhost:5173
#    默认账号: mjsk / mjsk（admin）
#    立即看到主界面 → 上传图片 → 右侧栏点"开始识别" → 几秒到几十秒出结果
```

> 💡 **手机访问**：电脑和手机同一 WiFi 下，浏览器开 `http://<电脑局域网IP>:5173`。

### 端口速查

| 端口 | 服务 | 改端口方式 |
|------|------|-----------|
| 5173 | 前端 (Vite dev) | `frontend/vite.config.js` 里的 `server.port` |
| 8000 | 后端 (FastAPI) | `backend/.env` 的 `PORT` |
| 7950 | OCR 推理 (llama-cpp-server) | 模型包里的启动配置 |
| 8001 | MCP HTTP（仅 HTTP 模式用） | `backend/.env` 的 `MCP_HTTP_PORT` |

> ⚠️ **v0.0.4 之前的版本默认后端端口是 8080**（8000 容易被其他服务占用）。现在已切到 8000。如果还是看到 8080 字样，把 `backend/.env` 改成 `PORT=8000`，并确认 `frontend/vite.config.js` 的 proxy target 是 `http://localhost:8000`（不是 8080）。

---

## 首次启动验证清单

按顺序逐项确认，跳过任一项都会出怪问题：

| # | 检查项 | 期望 | 出错怎么办 |
|---|--------|------|-----------|
| 1 | `nvidia-smi` 看到显卡 | GPU 列表 | 没装驱动或装了 conda cuda 没用 → 重装 NVIDIA 驱动 |
| 2 | 跑 `startPaddleOCR.bat` 后 5s 内 | "found N CUDA devices" | 驱动问题；看任务管理器 GPU 显存是否上升 |
| 3 | `curl http://localhost:7950/v1/models` | 返回模型 JSON | 端口被占 / 模型没解压完 |
| 4 | `start_all.bat` 启动后端窗口 | "Application startup complete" + "PaddleOCRVL pipeline pre-initialized" | conda env 没创建 → 重新跑 `setup_env.bat` |
| 5 | 浏览器开 http://localhost:5173 | 登录页 | 前端 5173 没起来 → 看前端窗口报错 |
| 6 | 用 `mjsk/mjsk` 登录 | 跳转主页，顶部有"管理后台"按钮 | 密码错 → 看 [默认账号与登录](#默认账号与登录) |
| 7 | 上传一张测试图片 + 点"开始识别" | 几秒到几十秒出结果 | OCR 慢 → 第一次 GPU 初始化要 30s-2min，正常 |

---

## 默认账号与登录

| 账号 | 密码 | 角色 | 何时创建 |
|------|------|------|----------|
| `mjsk` | `mjsk` | admin | **首次启动后端时自动创建**（`backend/main.py:_create_default_admin`） |

> ⚠️ **如果你登录 401 / "用户名或密码错误"**：
> 1. 检查后端启动日志有没有 `[OK] Default admin user created (mjsk)`（首次）或 `role: admin` 写入（已有此用户时）
> 2. 密码可能被改过（你或别的 admin 改过）。**重置密码**：
>    ```python
>    # 一次性脚本
>    import bcrypt, sqlite3
>    c = sqlite3.connect(r"<项目根>\backend\ocr_web.db")
>    c.execute("UPDATE users SET hashed_password=?, role='admin', is_active=1 WHERE username='mjsk'",
>              (bcrypt.hashpw(b"mjsk", bcrypt.gensalt()).decode(),))
>    c.commit()
>    ```
> 3. **完全重置**（慎用，会删所有用户和识别结果）：删 `backend/ocr_web.db` 后重启后端

非 admin 用户需要 admin 先到 **管理后台 → 邀请码 → 生成** 一个邀请码，再去 `/register` 注册。

---

## 配置说明（.env）

后端配置都在 `backend/.env`，首次启动会自动生成（`SECRET_KEY` 留空时）。直接修改后重启后端生效。

```env
# === 必看 ===
PORT=8000                            # 后端端口（默认 8000；改成其他需同步改 vite proxy）
HOST=0.0.0.0                          # 0.0.0.0 = 允许局域网访问（手机访问用）
DATABASE_URL=sqlite:///./ocr_web.db    # 默认 SQLite；改 MySQL 见下方注释

# === 认证（首次启动会自动生成） ===
SECRET_KEY=                          # 留空 → 启动时随机生成 + 回写 .env（多进程共享）
ACCESS_TOKEN_EXPIRE_MINUTES=1440      # Web UI JWT 24h 过期
AUTO_GENERATE_SECRET_KEY=true         # false = 永远不自动生成（生产用）

# === 文件存储 ===
UPLOAD_DIR=./uploads                 # 上传文件目录
EXPORT_DIR=./exports                 # 导出文件目录
MAX_FILE_SIZE=10485760               # 单文件 10MB 上限

# === OCR 推理 ===
OCR_SERVER_URL=http://127.0.0.1:7950/v1

# === MCP（Claude / Cursor / OpenCode 用） ===
MCP_USERNAME=mcp_service
MCP_PASSWORD=                         # 留空 → 启动时随机生成 + 打印一次
MCP_HTTP_HOST=127.0.0.1
MCP_HTTP_PORT=8001
MCP_AUTH_ENABLED=true                 # HTTP 模式鉴权开关
MCP_API_KEY_PREFIX=mjocr-             # API key 前缀

# === CORS / 限流 / 信任主机 ===
CORS_ORIGINS=["http://localhost:5173","http://localhost:3000"]
RATE_LIMIT_ENABLED=true
TRUSTED_HOSTS=["*"]                  # 生产环境改成 ["your.domain.com"]

# === 前端 UI 不需要看，但为完整性列出 ===
DEBUG=false                          # true 时 FastAPI 返回详细错误堆栈
```

> 💡 **SECRET_KEY 怎么工作**：所有进程（后端 FastAPI + MCP server）都从同一个 .env 读这个 key。如果留空，第一次启动会随机生成并回写 .env，让所有进程共用同一个 key。如果你想强制重新生成，删掉 .env 里的 `SECRET_KEY=` 这一行（连同值）再重启。

---

## MCP 集成

让 Claude Desktop / Cursor / VSCode / OpenCode 等 AI 客户端能直接调你的 OCR 服务。两种模式：

| 模式 | 适用 | 鉴权 |
|------|------|------|
| **stdio**（推荐新手） | 客户端和服务器同一台机器 | 不要密码 |
| **HTTP** | 远程 / 多客户端 / 想给同事用 | 要 API key |

### 模式 A：stdio（最简单，本机用）

启动 MCP server：

```powershell
# 启动 MCP server (stdio 模式)
.\start_mcp.bat
# 弹出窗口，停留不关（stdio 必须保持运行）
```

配置客户端（任选一个）：

**OpenCode**（`%USERPROFILE%\.config\opencode\opencode.jsonc`）：
```jsonc
{
  "mcp": {
    "ocr-web": {
      "type": "local",
      "command": [
        "D:\\SOFTWARE\\Anaconda\\envs\\PaddleOCR-Server\\python.exe",
        "-m", "mcp_server"
      ],
      "cwd": "C:\\Users\\79916\\Documents\\Code\\OCR扫描工具服务器\\backend"
    }
  }
}
```

**Claude Desktop**（`%APPDATA%\Claude\claude_desktop_config.json`）：
```json
{
  "mcpServers": {
    "ocr-web": {
      "command": "python",
      "args": ["-m", "mcp_server"],
      "cwd": "C:\\Users\\79916\\Documents\\Code\\OCR扫描工具服务器\\backend"
    }
  }
}
```

**VSCode** (`.vscode/settings.json`)：把 `mcp.servers` 段同上。

**Cursor**：`Settings → MCP → Add new MCP server`，名称 `ocr-web`，命令 `python -m mcp_server`，cwd 填 `backend/`。

**⚠️ 关键：**

- `command` 里的 `python` 必须用 **conda env 的绝对路径**（如 `D:\\SOFTWARE\\Anaconda\\envs\\PaddleOCR-Server\\python.exe`），否则客户端拿不到 PaddleOCR/PyPDF 等依赖
- `cwd` 必须指向 `backend/` 目录
- 重启客户端让配置生效
- 验证：`opencode mcp list`（OpenCode）应该看到 `ocr-web local connected 12 tools`

### 模式 B：HTTP（远程 / 给同事用）

**只换启动方式**：用 `start_mcp_http.bat` 代替 `start_mcp.bat`，会启动 HTTP 模式监听 `127.0.0.1:8001`。

**鉴权方式**：HTTP 模式要求 `Authorization: Bearer <API key>`。API key 在 **Web UI → 顶部菜单 → API keys → 创建** 生成（不是普通登录密码，是单独的字符串）。

> 🔑 **API key 长这样**：`mjocr-AbCd1234EfGh5678IjKl9012MnOp3456QrSt`（49 字符，前缀 `mjocr-` 用来一眼识别用途）。完整 key **只在创建瞬间显示一次**，关掉弹窗就再也看不到——只能删了重建。
>
> 选 scope：
> - 读 + 写（默认）：能调用所有 OCR 工具
> - 加 `admin` scope（仅 admin 账号可见）：能调管理类工具（未来扩展）
>
> 过期时间：
> - 永不过期（默认）
> - 7 / 30 / 90 / 365 天
> - 自定义日期

**配置 OpenCode**（`opencode.jsonc`）：
```jsonc
{
  "mcp": {
    "ocr-web-http": {
      "type": "remote",
      "url": "http://127.0.0.1:8001/mcp",
      "headers": {
        "Authorization": "Bearer mjocr-从WebUI复制的key"   // ← 注意 Bearer 前缀！
      }
    }
  }
}
```

**⚠️ 90% 的 HTTP 模式 401 错误都是漏了 `Bearer ` 前缀。** 必须是 `Authorization: Bearer mjocr-...`，不是 `Authorization: mjocr-...`。

**Claude Desktop / VSCode / Cursor HTTP 模式**：
```json
{
  "mcpServers": {
    "ocr-web": {
      "url": "http://127.0.0.1:8001/mcp",
      "headers": { "Authorization": "Bearer mjocr-你的key" }
    }
  }
}
```

### MCP 工具列表（12 个）

| 工具 | 用途 |
|------|------|
| `ocr_status` | 检查 OCR 服务是否在线 |
| `get_result` / `list_recent_results` / `list_recent_tasks` | 读取结果 |
| `recognize_file` / `recognize_bytes` | 识别图片 / PDF（路径或 base64） |
| `retry_result` | 重试失败项 |
| `export_markdown` / `export_html` / `export_json` / `export_word` / `export_zip` | 多种格式导出 |

### 典型对话流

> 用户："识别 `D:/test/circuit.png` 并保存为 Word"
>
> LLM：`ocr_status` → `recognize_file(file_path="D:/test/circuit.png")` → 拿到 `result_id` → `export_word(result_ids=[123], save_path="D:/test/circuit.docx")` → "已保存"

### 排错

| 症状 | 原因 | 修法 |
|------|------|------|
| `opencode mcp list` 看不到 ocr-web | 配置未生效 | 完全退出 OpenCode 再开 |
| `invalid_token (status=401)` | 漏 `Bearer ` 前缀 | 改 header 格式 |
| 401 但 token 看着对 | 旧版本 MCP 进程用 JWT 验证 | 改完 `start_mcp_http.bat` 后**重启整个 MCP 进程** |
| `401` + 后台 OAuth 探测 | 正常，OpenCode 在自动探测 | 无视，401 后会自愈 |
| 工具调用返回 500 | OCR 推理没启动 / GPU 没识别 | 看 MCP server stderr 日志 |

---

## API 接口速查

完整 Swagger：http://localhost:8000/docs

| 分类 | 端点 | 说明 |
|------|------|------|
| **认证** | `POST /api/auth/register` | 注册（需邀请码） |
| | `POST /api/auth/login` | 登录拿 JWT |
| | `GET /api/auth/me` | 当前用户信息 |
| | `PUT /api/auth/me/password` | 改自己密码 |
| | `GET /api/auth/users` | 用户列表（admin） |
| | `PUT /api/auth/users/{id}/role` | 改角色（admin） |
| | `PUT /api/auth/users/{id}/status` | 启用/禁用（admin） |
| | `DELETE /api/auth/users/{id}` | 删用户（admin） |
| **文件** | `POST /api/upload/images` | 上传图片/PDF（PDF 自动逐页渲染） |
| | `GET /api/upload/images` | 待识别图片列表 |
| | `DELETE /api/upload/images/{id}` | 删除已上传 |
| **OCR** | `POST /api/ocr/recognize` | 提交识别任务 |
| | `POST /api/ocr/retry` | 重试失败项 |
| | `GET /api/ocr/tasks` | 任务列表 |
| | `GET /api/ocr/results` | 结果列表 |
| | `GET /api/ocr/results/{id}` | 单个结果 |
| | `DELETE /api/ocr/tasks/{id}` | 软删除任务 |
| | `WS /api/ocr/ws/{user_id}` | 实时进度推送 |
| **导出** | `POST /api/export/download` | 单结果导出（md/html/json/word），文件名 = 原文件名，如 `合同 (第1页).md` |
| | `POST /api/export/merge` | 整合 ZIP，文件名 = 上传的 PDF/图片名（如 `合同.zip`，包内 `合同.md` + `imgs/`）；只打包本次结果引用到的图片 |
| **API Key** | `POST /api/keys` | 创建（返回完整 key 仅此一次） |
| | `GET /api/keys` | 列表（admin 看全部） |
| | `PATCH /api/keys/{id}` | 改名 / 启用禁用 |
| | `DELETE /api/keys/{id}` | 硬删 |
| **管理** | `GET /api/admin/tasks` `GET /api/admin/results` | 全用户视角 |
| | `DELETE /api/admin/tasks/{id}` | 硬删任务 + 级联删结果 |
| | `GET /api/admin/stats` | 统计 |
| | `POST/GET/DELETE /api/admin/invitation-codes/` | 邀请码 CRUD |

---

## 常见问题（踩坑速查）

> 按出现频率排序，看到症状直接翻到对应条目。

### 🔴 启动期

**Q: 启动后端报 `[Errno 13] bind on ('0.0.0.0', 8000)` 失败**
A: 8000 已被占用。两个方案：
1. `backend/.env` 改 `PORT=8001`，同步 `frontend/vite.config.js` 的 proxy target
2. 查谁占的：`netstat -ano | findstr :8000` → 看 PID → 决定 kill 或换端口

**Q: 后端启动慢/卡在 "Loading model"**
A: 第一次 PaddleOCRVL 初始化要 30s-2min（加载几 GB 模型到 GPU），正常。等 `Application startup complete` 即可。

**Q: 后端报 `RuntimeError: Address already in use` 但 8000 看起来没被占**
A: 多半是后端之前没正常退出，僵尸进程占着端口。`tasklist /FI "IMAGENAME eq python.exe"` 看所有 python 进程，kill 多余的。

**Q: `setup_env.bat` 跑完报 "ResolutionImpossible"**
A: 依赖版本冲突。`backend/requirements.txt` 已修复（用 `>=` 不用 `==`）。如果还报，删 conda env 重建：
```bash
conda env remove -n PaddleOCR-Server
.\setup_env.bat
```

**Q: 前端 `npm run dev` 报 4 个 CVE 漏洞**
A: 已升级 vite 5→6.4.3、`@vitejs/plugin-vue` 4→5.2.4。`npm audit fix` 可清掉剩下的 form-data 警告。

**Q: 改了 `backend/.env` 不生效**
A: 必须**重启后端进程**——python 不像 node 那样热加载。`Ctrl+C` 关掉后端窗口再 `start_all.bat`。

### 🟡 运行期

**Q: 登录返回 401 "用户名或密码错误"**
A: 见 [默认账号与登录](#默认账号与登录) 的密码重置方法。

**Q: 登录后 `/me` 也返回 401**
A: 这是 **python-jose 3.x 默认会校验 aud/iss** 引起的 bug。本项目 `utils/security.py:get_current_user` 的 `jwt.decode` 已加 `options={"verify_aud": False, "verify_iss": False}` 修复。如果你 fork 出去遇到这问题，照改即可。

**Q: 弹窗 "已删除" 看不到文字（白底白字）**
A: Vant 4 Notify + Popup 的 CSS 级联 bug。本项目 `App.vue` 已加全局兜底。如果你 fork 出去：
```css
/* App.vue 全局样式 */
.van-notify { background: #323233 !important; color: #fff !important; }
```

**Q: 后端日志反复打 `WARNING: Invalid HTTP request received.`**
A: 局域网端口扫描 / Vite HMR 预热 / Clash 健康检查发裸 TCP 字节。已在 `main.py` 加 `_DropInvalidHttpWarning` 过滤。本地无影响。

**Q: 端口冲突 + Manager.exe 占 8000**
A: 可能是挖矿木马伪装。**不要直接 kill**（父进程会立刻重启）。建议杀毒全盘扫 + 改用其他端口（8001 / 9000 等）。

**Q: Vite proxy 报 ECONNREFUSED on /api/...**
A: 前端访问 `/api/xxx` 时 vite 转发到后端失败。两个原因：
1. 后端没启动 → 看后端窗口报错
2. `vite.config.js` 的 proxy target 端口和后端实际端口不一致（之前是 8080，改成 8000 了）

### 🔵 OCR 识别期

**Q: 识别速度很慢（每张 > 1min）**
A: 几种可能：
- **首次加载**（前几张）：GPU 初始化 + 模型加载，正常要 30s-2min
- **CUDA 没用上**：看 `nvidia-smi` 显存有没有用起来；没装 paddlepaddle-gpu 而是装成了 CPU 版
- **图片太大**：> 4K 像素会非常慢；先压缩到 2K
- **并发太多**：`backend/main.py` 用了 `ThreadPoolExecutor(max_workers=1)` 串行

**Q: 识别结果中文乱码**
A: PDF 源文件是扫描版（不是文字版），pypdfium2 渲染的图片 → PaddleOCR 识别。**纯文字版 PDF** 需要其他方案，本项目暂不支持。

**Q: 公式不渲染（看到 $...$ 原样）**
A: KaTeX CDN 加载失败（需要外网）。离线方案：把 KaTeX 下载到 `frontend/public/katex/`，改 `frontend/index.html` 引用本地路径。

**Q: 公式渲染错位 / 重叠**
A: KaTeX 渲染后高度计算问题。刷一次页面（KaTeX 首次加载）或调小字号。

### 🟣 MCP 集成期

**Q: `opencode mcp list` 看不到 ocr-web**
A: 配置未生效。完全退出 OpenCode（不是最小化）再开。

**Q: `invalid_token (status=401)` + 后跟一堆 `/.well-known/...` 404**
A: 见 [MCP 排错](#排错) 表。"Bearer " 前缀漏了、或者 MCP server 还在跑旧版本。

**Q: 工具调用返回 `Tool result missing due to internal error`**
A: 看 MCP server 启动窗口的 stderr 日志，定位是工具内部错误（OCR 失败 / DB 错 / 文件权限）。

**Q: MCP HTTP 端口 8001 访问被拒**
A: 没启动 `start_mcp_http.bat`，或者 MCP_AUTH_ENABLED=false 时不监听。检查 `.env` 的 `MCP_AUTH_ENABLED=true`。

### ⚪ 前端 UI 期

**Q: 所有弹窗/Toast 看不到（白底白字）**
A: 见上文"弹窗已删除看不到文字"。App.vue 全局 `!important` 兜底可解决。

**Q: 暗色主题在 API Keys 页面不生效 / 反而污染其他页面**
A: 这是 Vant 4 `:deep()` 没有父作用域限定的坑。本项目已修复：所有深选择器都加 `.api-keys-page` 前缀。

---

## 故障排查工具

### 看后端日志
后端窗口本身就是 stdout/stderr，但不便复制。可重定向：
```powershell
# 重启时指定日志文件
.\start_backend.bat > "C:\logs\backend.log" 2>&1
```

### 看 MCP 日志
```powershell
# 同上
.\start_mcp.bat > "C:\logs\mcp.log" 2>&1
```

### 看前端网络请求
浏览器 F12 → Network → 过滤 `api/` → 看哪个请求 4xx/5xx。

### 关键检查命令

```powershell
# GPU
nvidia-smi

# OCR 推理
curl http://localhost:7950/v1/models

# 后端
curl http://localhost:8000/api/auth/login -X POST -H "Content-Type: application/json" -d '{"username":"mjsk","password":"mjsk"}'

# 前端
curl -I http://localhost:5173

# 数据库
python -c "import sqlite3; c=sqlite3.connect(r'backend\ocr_web.db'); print(c.execute('SELECT id,username,role,is_active FROM users').fetchall())"

# 查看端口占用
netstat -ano | findstr :8000
netstat -ano | findstr :5173
netstat -ano | findstr :7950
netstat -ano | findstr :8001
```

---

## 如何重置

| 想重置 | 操作 |
|--------|------|
| **单个用户密码** | 登录 admin → 管理后台 → 用户管理 → 找用户 → 编辑。或用 [默认账号与登录](#默认账号与登录) 的 SQL 脚本 |
| **整个数据库**（所有用户、所有识别结果都清空） | 删 `backend/ocr_web.db` → 重启后端（自动重建表 + 默认 admin） |
| **Conda env**（依赖乱了） | `conda env remove -n PaddleOCR-Server` → `.\setup_env.bat` |
| **前端 node_modules** | `cd frontend; rmdir /s /q node_modules; npm install` |
| **MCP API key 泄露** | Web UI → API keys → 找泄露的 key → 点删除（立即吊销） |
| **完全重新开始** | 1) 停止所有 .bat 窗口 2) 删 `backend/ocr_web.db` 3) 删 `backend/uploads/*` `backend/exports/*` 4) `conda env remove -n PaddleOCR-Server` 5) `rmdir /s /q frontend\node_modules` 6) `.\setup_env.bat` |

---

## 架构说明

> 想知道"这玩意怎么工作的"才需要看这节。用得到的功能不需要理解这些。

### 整体流程

```
用户上传文件 → 存到 uploads/{user_id}/
  ├── 图片：原样存
  └── PDF：pypdfium2 200 DPI 渲染成 PNG

前端提交识别 → POST /api/ocr/recognize
  ├── 创建 OCRTask + 关联 OCRResult
  ├── ThreadPoolExecutor 异步执行（max_workers=1，GPU 串行）
  ├── PaddleOCRVL 调 llama-server (端口 7950) 推理
  └── 结果存 markdown_text / json_data

前端轮询 / WebSocket → 进度 → 加载结果 → 渲染
  ├── Markdown → renderHtml() → KaTeX renderMathInElement()
  └── 导出 ExportService → markdown/html/json → pandoc → .docx
```

### 软删除 vs 硬删除

| 操作 | 行为 | 谁能做 |
|------|------|--------|
| 用户删自己的历史 | 软删除（设 `deleted_at`） | 普通用户 |
| Admin 删任意任务 | 硬删除（级联删结果） | admin |

软删除的数据在 DB 里还在，admin 仍能查到（审计追溯）。完全清理跑 `delete` API 或清 DB。

### 公式渲染管线

1. PaddleOCR 输出 LaTeX 源码 `$...$` / `$$...$$`
2. 后端 `_md_to_html()` 把 `$...$` 转成 KaTeX 的 `\(...\)` / `\[...\]`（HTML 导出）
3. 前端 `renderMathInElement()` 调 KaTeX auto-render 渲染为 SVG/HTML
4. Word 导出：HTML 通过 pandoc 转 DOCX，公式/表格/图片由 pandoc 原生支持

### 线程安全

- OCR 管道初始化用 `threading.Lock` 双重检查（防多线程并行初始化导致 GPU 资源竞争）
- `ThreadPoolExecutor(max_workers=1)` 保证 GPU 推理串行
- 应用关闭时 `executor.shutdown(wait=True)` 等待当前任务完成

### Keep-Alive 缓存

`App.vue` 用 `<keep-alive include="Home">` 缓存主页——切到历史/管理后再切回来，文件列表和识别结果都还在（不用重新加载）。

---

## 许可证

MIT License
