# CLAUDE.md

## Agent skills

### Issue tracker

Issues and specs live as markdown files under `.scratch/<feature-slug>/` (one feature per directory, `spec.md` + per-ticket files under `issues/`). See `docs/agents/issue-tracker.md`.

### Triage labels

Use the five canonical triage labels as-is: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout: `GLOSSARY.md` and `docs/adr/` live at the repo root. See `docs/agents/domain.md`.

## 共用 Agent 環境（Claude Code / OpenClaw / Hermes）

三個 AI 工具共用同一份 Skills 與 MCP 設定（2026-12-15 建立）。CC Switch 只管理 Claude Code 和 Hermes；OpenClaw 不在其管理範圍，靠原生掃描共用目錄取得技能。

### Skills 共用

- Master copy 在 `~/.agents/skills/`（CC Switch 的 `skillStorageLocation` 設為 `unified`）。
- OpenClaw 原生掃描此目錄，不需要任何設定。
- Claude Code 和 Hermes 透過符號連結讀取：
  - `~/.claude/skills/<name>` → `~/.agents/skills/<name>`
  - `~/.hermes/skills/<name>` → `~/.agents/skills/<name>`
- 新增共用技能流程：
  1. 建立 `~/.agents/skills/<name>/SKILL.md`（YAML frontmatter 必含 `name` 和 `description`，description 越具體越容易觸發）。
  2. `ln -s ~/.agents/skills/<name> ~/.claude/skills/<name>`
  3. `ln -s ~/.agents/skills/<name> ~/.hermes/skills/<name>`
  4. 新 session 生效。經 CC Switch 安裝的技能會自動完成上述同步，OpenClaw 永遠不用動。
- 修改技能內容：直接改 `~/.agents/skills/` 的 master copy，三邊同步生效，不要改個別副本。
- 驗證指令：`hermes skills list | grep <name>`、`openclaw skills list | grep <name>`、`ls ~/.claude/skills/`。

### MCP 共用

三個工具設定相同的四個 stdio server：

| Server | 指令 |
|--------|------|
| `filesystem` | `/Users/skyyu6407/.local/node26/bin/npx -y @modelcontextprotocol/server-filesystem@latest /Users/skyyu6407/claude/workspace` |
| `fetch` | `/Users/skyyu6407/.local/bin/uvx mcp-server-fetch`（uv/uvx 從 Hermes 內建工具鏈複製，不依賴 Hermes 更新） |
| `playwright` | `/Users/skyyu6407/.local/node26/bin/npx -y @playwright/mcp@latest`（chromium 已裝於 `~/Library/Caches/ms-playwright`） |
| `perplexity` | `/Users/skyyu6407/.local/node26/bin/npx -y @perplexity-ai/mcp-server`（需 `PERPLEXITY_API_KEY` 環境變數，key 已寫入三份設定檔的 env 區塊） |

設定檔位置：

- Claude Code：`~/.claude.json` 的 `mcpServers`（user scope）。playwright 由外掛提供，未另設。
- OpenClaw：`~/.openclaw/openclaw.json` 的 `mcp.servers`。
- Hermes：`~/.hermes/config.yaml` 的 `mcp_servers`。

新增共用 MCP：三個設定檔各加一筆相同定義，指令路徑一律用絕對路徑（避免 PATH 差異）。

### claude-mem 持久記憶（2026-12-19 安裝）

claude-mem（`thedotmack/claude-mem`，v17.14.0，Apache-2.0）為 AI agent 提供跨 session 持久記憶：hooks 擷取工具活動 → 本地 worker → observer agent 記觀察 → SQLite 儲存 → 下次 session 漸進注入。倉庫已克隆至 `/Users/skyyu6407/claude/workspace/claude-mem/`。

- 安裝方式：`npx claude-mem install --setup browser`（互動式，瀏覽器完成選擇）；Bun 1.5.0 已自動補裝，launcher 在 `~/.local/bin/claude-mem`。
- Worker：本地 HTTP 服務，埠 **37701**（37700 + uid%100，非文件預設的 37777），健康檢查 `curl http://127.0.0.1:37701/health`。
- 資料位置：`~/.claude-mem/`（SQLite `claude-mem.db`、`settings.json`）。
- 各工具整合狀態：
  - Claude Code：外掛已註冊。
  - OpenClaw：外掛在 `~/.openclaw/extensions/claude-mem/`，註冊於 `~/.openclaw/openclaw.json` 的 `plugins.entries.claude-mem`（`enabled: true`、`workerPort: 37701`、`project: "openclaw"`、`syncMemoryFile: true`、`hooks.allowConversationAccess: true`——2026.12.10 版本必要，否則 `before_prompt_build`／`agent_end` 會被擋）。
  - Hermes：外掛在 `~/.hermes/plugins/claude-mem`，`~/.hermes/config.yaml` 已加 `memory.provider: claude-mem` 與 `mcp_servers.claude-mem`。
  - OpenCode：外掛在 `~/.config/opencode/plugins/claude-mem.js`。
  - Codex CLI：本機未安裝，整合失敗屬預期，不影響其他工具。
- 驗證（2026-12-19）：gateway 重啟後日誌出現 `[claude-mem] OpenClaw plugin loaded — v1.0.0 (worker: 127.0.0.1:37701)`；8 個 hooks、5 個斜線指令（`/claude_mem_status`、`/claude-mem-search`、`/claude-mem-recent`、`/claude-mem-timeline`、`/claude_mem_feed`）。
- Discord 觀察串流（observationFeed）：暫緩啟用。日後要開需在 `plugins.entries.claude-mem.config` 加 `observationFeed` 設定（`channel: "discord"`、`to: <頻道 ID>`）。
- 注意：gateway 會警告「can't verify where this plugin came from」（record-missing），因外掛手動置於 extensions 目錄、不在 ClawHub 註冊表；載入與運作正常，無需處理。
- 維護指令：`npx claude-mem doctor`（健檢）、`npx claude-mem status`（worker 狀態）。

### 本機生圖與影片分工（2026-12-26 調校）

- **生圖一律走 mflux**：共用技能 `qianwen`，入口是 `~/.agents/skills/qianwen/scripts/imggen.py`。**影片與片頭流程才用 ComfyUI**，不要為了生圖啟動它。兩者都用本地模型，不走雲端。
- 檔位（1024×1024 實測生成時間）：草稿 20 步約 63 秒；成品 40 步加步數快取 0.25 約 90 秒。對照：ComfyUI 的 Qwen-Image fp8 約 74 秒**一步**。
- 腳本會先檢查記憶體（可用需達 18 GB；不足時先請閒置的 ComfyUI 釋放），並限制同時最多 2 張。離開碼 3＝記憶體不足、4＝已有 2 張在跑、5＝找不到模型。
- ComfyUI 外掛 `~/Documents/預設專案/ComfyUI/custom_nodes/idle_release`：閒置 120 秒後釋放模型（實測 23 GB → 2.5 GB）。
- `~/.hermes/skills/qianwen` 已改為指向共用目錄的符號連結，原版備份在 `~/.hermes/backups/qianwen-20261226/`。OpenCode 也會直接掃描 `~/.agents/skills/`，不需另外設定。
- OpenCode 貼圖改圖（2026-12-26）：貼上的圖只存在 `~/.local/share/opencode/opencode.db`，沒有檔案。先跑同資料夾的 `opencode_paste.py` 取得路徑，再交給 `imggen.py --ref`。它靠 OpenCode 提供的 `OPENCODE_SESSION_ID` 鎖定目前對話，在其他工具中不能用；OpenCode 改版後若失效，先查 `session_message` 的格式。
- 規格與計畫：`.scratch/image-gen-tuning/`。

### 注意事項

- OpenClaw 和 Hermes 的記錄副本分別在 `~/.openclaw/workspace/MEMORY.md` 和 `~/.hermes/MEMORY.md`（2026-12-15 同步建立）；修改共用環境設定時，三份記錄（本檔、兩份 MEMORY.md）要一起更新。
- 測試 agent 是否載入技能/MCP 時，一律開新 session（OpenClaw 加 `--session-id <新代號>`），否則會被主 session 的舊對話脈絡誤導。
- CC Switch 重啟前先確認設定已存檔；它將 skills 同步到 Claude Code/Hermes 的方式是「符號連結優先、既有真實目錄則維持副本」。
- `safe-skill-install` 已於 2026-12-15 修正：掃描器路徑改指共用目錄、決策表翻正為「分數越高越危險，≥51 不安裝」。
- 2026-12-19 MCP 驗證：三份設定檔定義一致（filesystem、fetch、playwright 均為絕對路徑），實測 filesystem、fetch、playwright、github 四個 server 連線全部正常。
- 2026-12-19 新增 Perplexity MCP：本機 stdio 版 `@perplexity-ai/mcp-server`，三份設定檔各加一筆（含 `PERPLEXITY_API_KEY` env），語法驗證通過；API key 只存本機設定檔，切勿 commit 或外流。提供 `perplexity_search`、`perplexity_ask`、`perplexity_research`、`perplexity_reason`、`perplexity_context` 五個工具，依 API key 標準定價計費。
- 2026-12-19 Perplexity MCP 實測：直接 MCP handshake（initialize→tools/list→tools/call perplexity_search）成功，API key 有效；`claude mcp list` 顯示 ✔ Connected；`hermes mcp test perplexity` 通過（5 個工具）；`openclaw mcp doctor` 顯示 ok（僅警告 key 以明文存於設定檔，屬預期）。
- 2026-12-19 技能轉共用：`mattpocock/skills` 原為 Claude Code 外掛（v1.3.2），已將其中 11 個技能（code-review、codebase-design、diagnosing-bugs、domain-modeling、pr、prototype、research、tdd、wizard、grilling、writing-for-agents）複製到 `~/.agents/skills/` 並補符號連結，原外掛已解除安裝。三工具均已驗證載入。
- 2026-12-19 CC Switch 技能轉共用：CC Switch 原存放在 `~/.cc-switch/skills/` 的 6 個技能（find-skills、graphify、ponytail、skill-security、ui-ux-pro-max、using-superpowers）已遷移至 `~/.agents/skills/`，`~/.cc-switch/skills/` 已清空；Claude Code 與 Hermes 的符號連結重新指向共用目錄。共用目錄當時有 20 個技能（2026-12-26 為 22 個），OpenClaw 原生掃描即可全部取得。
- 2026-12-19 graphify 檔名修正：共用目錄的 `graphify/skill.md` 是小寫，Hermes 掃描器大小寫敏感導致載入失敗（macOS 檔案系統不區分大小寫故其他工具正常），已改名為 `SKILL.md`。三工具驗證 6 個新遷入技能全部載入成功。