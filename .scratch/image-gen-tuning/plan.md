# 本機生圖流程調校 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 所有 AI 工具生圖都走 mflux 千問 2.1，並在執行前守住記憶體。

**Architecture:** 共用技能 `qianwen` 附一支只用標準函式庫的包裝腳本 `imggen.py`，負責檔位、記憶體檢查、並行上限，再呼叫 mflux。ComfyUI 另加一個小外掛，閒置 120 秒後釋放模型。

**Tech Stack:** `/usr/bin/python3`（3.9，標準函式庫）、`unittest`、mflux 0.25.0、ComfyUI 0.50.0。

**Spec:** `.scratch/image-gen-tuning/spec.md`

## Global Constraints

- 草稿 20 步、成品 40 步；記憶體門檻 18 GB；最多同時 2 張；ComfyUI 閒置 120 秒釋放。
- 不下載任何模型；不改 `mosi`、`batch-image-pipeline`、`custom_nodes/warrior_opening`。
- 共用技能不含露骨提示詞段落；測試與對照圖只用一般題材。
- 覆寫或搬移前先備份；不停止不是自己啟動的程式，重啟 ComfyUI 前先問老大。
- `~/.agents`、`~/.hermes` 不是本 repo，沒有 commit 步驟；workspace 的 commit 等老大開口。
- 文件用繁體中文。

## Review Focus

1. 提示詞以 `-` 開頭或含引號、換行：原樣送到 mflux（Task 1 `test_prompt_is_passed_verbatim`）。
2. 工具逾時送出 SIGTERM：mflux 一併結束，不留下佔 15 GB 的孤兒程序（Task 1 `test_sigterm_stops_child`）。
3. 兩張幾乎同時啟動：第二張要把第一張尚未佔用的 18 GB 算進去（Task 1 `test_need_counts_jobs_still_loading`）。
4. ComfyUI 沒開或正在做影片：沒開照常生圖；忙碌時絕不要求它釋放（Task 1 `test_comfy_release_*`）。
5. 閒置倒數期間又送來新的影片工作：取消這次釋放（Task 4 `test_new_job_cancels_release`）。

---

### Task 1: 包裝腳本 `imggen.py`

**Files:**
- Create: `~/.agents/skills/qianwen/scripts/imggen.py`
- Test: `~/.agents/skills/qianwen/tests/test_imggen.py`

此時還沒有 `SKILL.md`，各工具不會載入未完成的技能。

**Interfaces (Produces):**
- 常數：`TIERS = {"draft": 20, "final": 40}`、`NEED_GB = 18.0`、`MAX_JOBS = 2`、`LOADING_SECONDS = 60`、`COMFY = "http://127.0.0.1:8188"`、`MODEL_DIRS`（先 `~/.omlx/models/hletrd/Qwen-Image-2.1-Uncensored-MLX-8bit`，後 `/Volumes/MediaDisk/models/hletrd/` 同名目錄）、`BIN = ~/venvs/mflux/bin`、`SLOT_DIR = ~/.cache/imggen`
- `parse_vm_stat(text: str) -> float`：(free + inactive + speculative + purgeable) × page size，單位 10⁹ bytes；page size 從第一行讀
- `need_gb(loading_jobs: int) -> float`
- `comfy_release(base: str = COMFY) -> bool`：連不上、忙碌都回 `False`；閒置才 POST `/free` 並回 `True`
- `acquire_slot(slot_dir: Path) -> Optional[Tuple[IO, int]]`：回傳（鎖住的檔案, 仍在載入期的其他工作數）
- `build_command(args, model: Path, output: Path) -> List[str]`
- `main(argv: Optional[List[str]] = None) -> int`

**CLI:** `imggen.py --prompt TEXT [--tier draft|final] [--size WxH] [--seed N] [--output PATH] [--ref PATH ...] [--check] [-- 其他 mflux 參數]`。預設 `draft`、`1024x1024`、隨機種子。離開碼：0 成功、3 記憶體不足、4 已有 2 張在跑、5 找不到模型或 mflux，其他沿用 mflux。成功時最後一行印 `OUTPUT: <絕對路徑>`。

- [ ] **Step 1: 寫失敗的測試**（`unittest`；用 `tempfile`、`unittest.mock`、`http.server`，不載入真模型）

```python
VM = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                   100000.
Pages active:                                 900000.
Pages inactive:                               200000.
Pages speculative:                             50000.
Pages purgeable:                               10000.
"""
def test_parse_vm_stat(self):
    self.assertAlmostEqual(imggen.parse_vm_stat(VM), 5.898, places=2)

def test_need_counts_jobs_still_loading(self):
    self.assertEqual(imggen.need_gb(0), 18.0)
    self.assertEqual(imggen.need_gb(1), 36.0)

def test_third_job_is_refused(self):
    a = imggen.acquire_slot(self.tmp); b = imggen.acquire_slot(self.tmp)
    self.assertEqual((a[1], b[1]), (0, 1))
    self.assertIsNone(imggen.acquire_slot(self.tmp))
    a[0].close()
    self.assertIsNotNone(imggen.acquire_slot(self.tmp))

def test_prompt_is_passed_verbatim(self):
    p = '-霓虹 "早安"\n第二行'
    cmd = self.build(["--prompt=" + p, "--tier", "final", "--seed", "7"])
    self.assertIn("--prompt=" + p, cmd)
    self.assertEqual(cmd[cmd.index("--steps") + 1], "40")
    self.assertTrue(cmd[0].endswith("mflux-generate-qwen-2.1"))

def test_ref_uses_edit_tool(self):
    cmd = self.build(["--prompt=x", "--ref", "a.png", "b.png"])
    self.assertTrue(cmd[0].endswith("mflux-generate-qwen-2.1-edit"))
    i = cmd.index("--image-paths"); self.assertEqual(cmd[i+1:i+3], ["a.png", "b.png"])

def test_low_memory_refuses(self):       # available_gb 固定回 10、comfy_release 回 False
    self.assertEqual(self.run_main(["--prompt=x"]), 3)
    self.popen.assert_not_called()

def test_low_memory_retries_after_comfy_release(self):  # available_gb 依序 10、30；release 回 True
    self.assertEqual(self.run_main(["--prompt=x"]), 0)
```

  另寫：`test_comfy_release_when_down`（未監聽的埠 → `False`）、`test_comfy_release_when_busy`（`queue_running` 非空 → `False` 且沒有收到 `/free`）、`test_comfy_release_when_idle`（→ `True`，收到的內容是 `{"unload_models": true, "free_memory": true}`）、`test_existing_output_is_not_overwritten`（`--output` 已存在 → 改用 `-2` 後綴，`OUTPUT:` 印實際路徑）、`test_sigterm_stops_child`（以假的 `BIN` 執行 `sleep 60`，對包裝腳本送 SIGTERM，5 秒內子程序消失）。

- [ ] **Step 2: 確認測試失敗**
  Run: `/usr/bin/python3 -m unittest discover -s ~/.agents/skills/qianwen/tests -v`
  Expected: `ModuleNotFoundError: No module named 'imggen'`
- [ ] **Step 3: 實作 `imggen.py`**
  鎖用 `fcntl.flock(LOCK_EX | LOCK_NB)` 鎖 `slot-0`、`slot-1`，檔內寫啟動時間；其他仍被鎖住且啟動未滿 60 秒的算「載入中」。釋放 ComfyUI 後最多等 20 秒，每 2 秒重查記憶體。`--check` 只印可用記憶體、所需記憶體、空位數和會用的模型路徑，不生圖。拒絕訊息用繁體中文，寫明目前數字與建議（稍後再試，或關閉閒置的模型）。
- [ ] **Step 4: 確認測試通過**　同 Step 2 指令，Expected: `OK`
- [ ] **Step 5: 真機驗證**
  Run: `imggen.py --check`，再跑 `imggen.py --prompt "a red bicycle leaning on a brick wall" --tier draft --seed 42 --output ~/Downloads/imggen-test.png`
  Expected: 離開碼 0，`OUTPUT:` 指向 1024×1024 的 PNG；打開看過內容正確，記下總秒數。

### Task 2: 檔位對照圖，請老大定案

**Files:**
- Create: `~/Downloads/imggen-compare/`（9 張原圖與 `compare.png`）
- Modify（視決定）: `imggen.py` 的 `TIERS`

**Interfaces:** Consumes Task 1 的 CLI；步數快取以 `-- --step-cache-ratio 0.25` 傳入。

- [ ] **Step 1: 依序生 9 張**（不並行，才量得準；種子都用 42，1024×1024）
  三個題材：寫實人像（穿毛衣的長者在窗邊看書）、中文招牌（黃昏街角木招牌，寫「早安咖啡」）、動漫插畫（穿雨衣的女孩和貓走在雨後街道）。三種設定：20 步、40 步、40 步＋快取 0.25。
- [ ] **Step 2: 拼成對照圖**　用 `~/venvs/mflux/bin/python` 的 PIL 排成 3×3，標上設定和 PNG 中繼資料裡的 `generation_time_seconds`。
- [ ] **Step 3: 送給老大看並等決定**　問：草稿 20 步是否夠用？成品要不要開快取？
- [ ] **Step 4: 套用決定**　若成品要開快取，成品檔位的文生圖指令加上 `--step-cache-ratio 0.25`（參考圖模式的 edit 工具沒有這個參數，不加），先補兩個斷言再改；重跑 Task 1 測試，Expected: `OK`。

### Task 3: 共用技能上線

**Files:**
- Create: `~/.agents/skills/qianwen/SKILL.md`、`~/.agents/skills/qianwen/references/model-recovery.md`（從 Hermes 版原樣複製）
- Move: `~/.hermes/skills/qianwen` → `~/.hermes/backups/qianwen-20261226`
- Create: `~/.claude/skills/qianwen`、`~/.hermes/skills/qianwen` 兩個符號連結

- [ ] **Step 1: 寫 `SKILL.md`**
  `name: qianwen`；`description: "本機生圖預設流程。Use when 使用者要求生成圖片、畫圖、插畫、海報、改圖或指名千問／Qwen-Image。用 mflux 執行，不要為了生圖啟動 ComfyUI；ComfyUI 只用於影片。"`
  內容依序：指令範例（草稿、成品、參考圖）；離開碼 3、4、5 各該怎麼回覆使用者，並寫明「不要改用 mflux 原始指令或 ComfyUI 繞過」；執行時限至少 600 秒或放背景；Task 2 量到的時間；原技能仍有效的注意事項（授權非商用、MediaDisk 停滯、寫實人像用英文提示詞加攝影參數、交付前看圖）。不含「尺度階梯」一節及其他露骨提示詞。
- [ ] **Step 2: 備份並換成連結**　先 `diff -r` 確認備份與原檔相同，再建立連結。
- [ ] **Step 3: 確認四個工具都看得到**
  Run: `hermes skills list | grep qianwen`；`openclaw skills list | grep qianwen`；`ls ~/.claude/skills/qianwen/SKILL.md`；`opencode api get /api/skill`
  Expected: 四者都有，且 Hermes 只列出一份 `qianwen`。
- [ ] **Step 4: 用新對話實測**
  OpenCode（今早走慢路的工具）：`opencode run --title imggen-check "畫一張紅色腳踏車靠在磚牆邊的草稿圖"`。Hermes：`hermes chat -Q -q "<同一句>"`。
  Expected: 兩者都執行 `imggen.py`，產出圖片，ComfyUI 的 `/history` 沒有新增工作。若權限詢問擋住，回報老大，不加 `--auto`。

### Task 4: ComfyUI 閒置釋放

**Files:**
- Create: `~/Documents/預設專案/ComfyUI/custom_nodes/idle_release/__init__.py`
- Test: `~/Documents/預設專案/ComfyUI/custom_nodes/idle_release/test_idle_release.py`

**Interfaces (Produces):** `install(queue_cls, delay: float = 120.0) -> None`，包住 `queue_cls.task_done` 與 `queue_cls.put`；`NODE_CLASS_MAPPINGS = {}`。

- [ ] **Step 1: 寫失敗的測試**（假的佇列類別，`delay=0.1`）

```python
def test_release_after_idle(self):
    q = self.make_queue(); q.put("a"); q.finish()
    time.sleep(0.3)
    self.assertEqual(q.flags, {"unload_models": True, "free_memory": True})

def test_new_job_cancels_release(self):
    q = self.make_queue(); q.put("a"); q.finish(); q.put("b")
    time.sleep(0.3)
    self.assertEqual(q.flags, {})

def test_task_done_arguments_and_result_pass_through(self):
    q = self.make_queue()
    self.assertEqual(q.task_done(1, {"r": 1}, status="s", process_item=None), "orig")
```

- [ ] **Step 2: 確認失敗**　Run: `/usr/bin/python3 -m unittest <測試檔>`，Expected: 找不到 `install`
- [ ] **Step 3: 實作**　`task_done` 後若 `get_tasks_remaining() == 0` 就啟動 daemon `threading.Timer`；`put` 取消它；到時再查一次仍為 0 才 `set_flag("unload_models", True)`、`set_flag("free_memory", True)`。在 ComfyUI 內載入時對 `execution.PromptQueue` 呼叫 `install`；在測試中直接匯入不得需要 ComfyUI 模組。
- [ ] **Step 4: 確認通過**　Expected: `OK`
- [ ] **Step 5: 重啟並實測**　先確認佇列是空的，**問過老大**再重啟（用既有的 `start_fast.sh`）。以 `Wan22_5B_Fast_文生影片` 的設定跑一段最短影片，用 `footprint -p <PID>` 記錄閒置前、完成後 3 分鐘的記憶體。
  Expected: 完成後 3 分鐘低於 10 GB。達不到就如實回報數字，並提議改成「做完影片後結束 ComfyUI」，不宣稱已解決。

### Task 5: 更正紀錄

**Files:**
- Modify: `CLAUDE.md`、`~/.openclaw/workspace/MEMORY.md`、`~/.hermes/MEMORY.md`（專案規定三份一起更新）
- Create: `~/.claude/projects/-Users-skyyu6407-claude-workspace/memory/project-local-image-gen.md`，並在 `MEMORY.md` 加一行

- [ ] **Step 1: 存更正到 claude-mem**　`save_memory`，專案「預設專案」與 `workspace` 各一筆，標題「更正 #941：本地生圖用 mflux，影片用 ComfyUI」，寫明仍然一律用本地模型。
- [ ] **Step 2: 確認搜尋結果**　搜尋「本地 生圖」，Expected: 更正出現在結果中；若 #941 仍排在前面，回報老大，不直接改資料庫。
- [ ] **Step 3: 更新三份環境紀錄**　各加一段：分工、`imggen.py` 位置、閒置釋放外掛、技能備份位置；共用技能數以 `ls ~/.agents/skills | wc -l` 的實際數字為準。
- [ ] **Step 4: 請老大看 diff**　問是否 commit。

## 還原方式

刪掉 `~/.hermes/skills/qianwen` 連結並把備份移回；刪掉 `~/.claude/skills/qianwen` 連結、`~/.agents/skills/qianwen`、`custom_nodes/idle_release`，重啟 ComfyUI。
