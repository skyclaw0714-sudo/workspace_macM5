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

三個工具設定相同的三個 stdio server：

| Server | 指令 |
|--------|------|
| `filesystem` | `/Users/skyyu6407/.local/node26/bin/npx -y @modelcontextprotocol/server-filesystem@latest /Users/skyyu6407/claude/workspace` |
| `fetch` | `/Users/skyyu6407/.local/bin/uvx mcp-server-fetch`（uv/uvx 從 Hermes 內建工具鏈複製，不依賴 Hermes 更新） |
| `playwright` | `/Users/skyyu6407/.local/node26/bin/npx -y @playwright/mcp@latest`（chromium 已裝於 `~/Library/Caches/ms-playwright`） |

設定檔位置：

- Claude Code：`~/.claude.json` 的 `mcpServers`（user scope）。playwright 由外掛提供，未另設。
- OpenClaw：`~/.openclaw/openclaw.json` 的 `mcp.servers`。
- Hermes：`~/.hermes/config.yaml` 的 `mcp_servers`。

新增共用 MCP：三個設定檔各加一筆相同定義，指令路徑一律用絕對路徑（避免 PATH 差異）。

### 注意事項

- OpenClaw 和 Hermes 的記錄副本分別在 `~/.openclaw/workspace/MEMORY.md` 和 `~/.hermes/MEMORY.md`（2026-12-15 同步建立）；修改共用環境設定時，三份記錄（本檔、兩份 MEMORY.md）要一起更新。
- 測試 agent 是否載入技能/MCP 時，一律開新 session（OpenClaw 加 `--session-id <新代號>`），否則會被主 session 的舊對話脈絡誤導。
- CC Switch 重啟前先確認設定已存檔；它將 skills 同步到 Claude Code/Hermes 的方式是「符號連結優先、既有真實目錄則維持副本」。
- `safe-skill-install` 已於 2026-12-15 修正：掃描器路徑改指共用目錄、決策表翻正為「分數越高越危險，≥51 不安裝」。
- 2026-12-19 MCP 驗證：三份設定檔定義一致（filesystem、fetch、playwright 均為絕對路徑），實測 filesystem、fetch、playwright、github 四個 server 連線全部正常。
- 2026-12-19 技能轉共用：`mattpocock/skills` 原為 Claude Code 外掛（v1.3.2），已將其中 11 個技能（code-review、codebase-design、diagnosing-bugs、domain-modeling、pr、prototype、research、tdd、wizard、grilling、writing-for-agents）複製到 `~/.agents/skills/` 並補符號連結，原外掛已解除安裝。三工具均已驗證載入。
- 2026-12-19 CC Switch 技能轉共用：CC Switch 原存放在 `~/.cc-switch/skills/` 的 6 個技能（find-skills、graphify、ponytail、skill-security、ui-ux-pro-max、using-superpowers）已遷移至 `~/.agents/skills/`，`~/.cc-switch/skills/` 已清空；Claude Code 與 Hermes 的符號連結重新指向共用目錄。共用目錄現有 20 個技能，OpenClaw 原生掃描即可全部取得。
- 2026-12-19 graphify 檔名修正：共用目錄的 `graphify/skill.md` 是小寫，Hermes 掃描器大小寫敏感導致載入失敗（macOS 檔案系統不區分大小寫故其他工具正常），已改名為 `SKILL.md`。三工具驗證 6 個新遷入技能全部載入成功。