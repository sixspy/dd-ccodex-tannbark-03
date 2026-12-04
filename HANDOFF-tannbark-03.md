# 交接文书 · tannbark-03（第二联）

- 工单编号：**tannbark-03**
- 现场事故指纹：**「丙班超载报警未清却合闸运转转鼓」**
- 复现夹具：**「超载未清却合闸运转」**（`fixtures/tb_f03_overload.json`，两者在同一夹具/同一测试窗口对读）
- 主链路（写死）：**「转鼓超载报警未清除禁合闸运转」**
- 争用锁名（写死）：**「超载合闸锁」**
- 收工时间：2026-12-04（夜班窗口）
- 结论：**三红已先见红，三红均已救绿；全量 `pytest` 23 项通过；并发双请求脚本退出码 0。**

---

## 一、取舍段（正确性口径，写死，不得再改）

**本单只择甲路径，禁止两路并用；乙路径（影子合闸匣）明确不实现。**

| 路径 | 口径 | 本单取舍 |
|---|---|---|
| **甲** | 超载清除核验与正式合闸写入**同事务落库**；事务内复读「未清除」报警权威状态并过策略闸，随后写正式合闸栏 `drum_close_stamps` 与转鼓合闸态；**任一核验失败或写入异常即 `rollback`，正式栏零新增**、转鼓仍「分闸/停转」 | ✅ **采用，唯一落库口径**（边界标识 `jia-same-tx`） |
| 乙 | 影子合闸匣暂存，正式合闸栏升正前零改，确认后原子升正 | ❌ **否决**：不建 shadow 表、不写暂存/升正接口、代码与页面均无第二套落库路径 |

**正确性口径（甲，逐字有效）**：

> 转鼓存在 `state='未清除'` 的超载报警时，合闸联锁服务在 `BEGIN IMMEDIATE` 同一事务内拒绝合闸，错误信息携带主链路「转鼓超载报警未清除禁合闸运转」，事务回滚；`drum_close_stamps` 对该转鼓的行数增量必须为 **0**。报警经「超载清除核验」置 `已清除`（凭核验单号）后，合闸事务把该张报警绑定到正式戳（`alarm_id`），同事务插入恰好一行 `state='正式'、boundary='jia-same-tx'、lock_name='超载合闸锁'` 的合闸戳，并置转鼓 `switch_state='合闸'、run_state='运转'`。

**落库边界必须可断言**（已由测试固化）：

- 拒绝路径：`tests/tb_f03_overload.py::test_uncleared_alarm_close_must_not_add_formal_row` 等断言 `SELECT COUNT(*) FROM drum_close_stamps` 前后均为 0；
- 事务回滚路径：`test_same_transaction_rollback_when_formal_insert_fails` 用连接代理令正式戳 INSERT 失败，断言回滚后正式栏 0 行、转鼓仍分闸、锁已释放；
- 正向路径：`test_clear_verification_then_close_writes_one_formal_stamp` 断言恰好 1 行且字段齐全；
- HTTP 边界：`test_http_close_returns_400_chain_and_viewer_is_forbidden` 断言 400 + 主链路、viewer 401、正式栏 0 行。

> 说明：`tests/tb_f03_mirage_gate.py` 守护的「页面不得假绿」是**跨路径的展示真值不变量**（灯色/`can_close` 只许绑定服务端投影），不是乙路径落库；它与甲口径不冲突，不构成两路并用。

---

## 二、先见红（pytest 必须先红，已执行并留档）

按规程先建夹具与三份测试、并发脚本，**未改动任何转鼓服务源码**即运行：

```bash
.venv/bin/pytest tests/tb_f03_overload.py tests/tb_f03_mirage_gate.py tests/tb_f03_race_load.py -q
# 结果：3 errors during collection，exit code 2
```

证据：`reports/tb_f03_red.log`

- `tb_f03_overload.py` → `ImportError: cannot import name 'drum_close_flow' from 'backend'`
- `tb_f03_mirage_gate.py` → `ImportError: cannot import name 'drum_load_flow'`
- `tb_f03_race_load.py` → `ImportError: cannot import name 'drum_close_flow'`

即三份点名测试在源码缺失/未实现状态下全部见红，随后才开始改源码。红灯指纹分别对应：甲侧「报警未清仍增正式合闸行」、乙侧「转鼓页把报警刷成可合闸假绿」、争用「超载合闸锁双成」。

---

## 三、改前逐文件通读（落实「禁止无测直线改」）

工单点名的五个服务/页面在本种子仓中本不存在（全仓检索 `转鼓/超载/合闸/报警/丙班/联锁/f03` 无任何残留），故按仓内既有约定（`*_flow.py` + `policy.py` + `mutex.py` + `store.py` + Vue3 选项式视图）新建并先通读了全部相邻落点：

- 后端：`app.py`（路由/鉴权/异常处理）、`backend/store.py`（SCHEMA/bootstrap/seed/stats）、`backend/policy.py`（RuleError 与不变量）、`backend/mutex.py`（既有锁语义）、`backend/identity.py`（账号/会话/写权限/审计）、`backend/tan_batch_flow.py`（正式结批「策略闸+mutex+事务+审计」最接近样板）、`backend/domain_ref.py`（手册/浸灰工序）、`tests/test_smoke.py`；
- 前端：`frontend/index.html`、`frontend/js/app.js`（页序/组件注册/登录壳）、`frontend/js/api.js`、`frontend/css/tannbark.css`、全部 10 个既有视图（重点 `dashboard.js / seal.js / pickle.js / batches.js / gauge.js / hides.js / handbook.js / stubs.js`）。

---

## 四、联改落点（压迫在转鼓负荷服务与合闸联锁服务，非只改角标）

| 工单角色 | 落点文件 | 职责 |
|---|---|---|
| 策略闸服务 | `backend/policy.py:63-95` | 主链路常量 `DRUM_OVERLOAD_CHAIN`、锁名 `OVERLOAD_LOCK_NAME="超载合闸锁"`、边界标识 `jia-same-tx`、纯判定 `drum_close_gate()`（未清报警/重复合闸） |
| 库表与边界 | `backend/store.py`（SCHEMA 新增 `drum_units / drum_load_readings / drum_overload_alarms / drum_close_stamps`；`connect()` 加 `busy_timeout`；`stats()` 加转鼓计数） | 正式合闸栏 `drum_close_stamps` 即「落库边界」；复用 `mutex_locks` 的 `UNIQUE(kind,ref_id)` 承载「超载合闸锁」。**账号表 users 与库路径解析 `db_path()` 未改** |
| 锁争用服务 | `backend/drum_lock_flow.py`（新） | `acquire_close_lock()` 用逐次唯一 holder 令牌做**严格 INSERT** 原子抢占（不用同 holder Upsert 覆盖），UNIQUE 冲突译成含锁名的 RuleError；`release_close_lock()` 按令牌精确释放；`list_close_locks()` |
| **转鼓负荷服务**（联改主落点 1） | `backend/drum_load_flow.py`（新） | 夹具幂等装载 `load_fixture()`；负荷采集与超载报警产生 `record_load()`；清除核验 `verify_clear_overload()`（红灯→绿灯唯一合法入口）；转鼓页权威投影 `drum_page_view()/list_drum_views()`（`lamp/alarm_active/can_close/close_label` 与灯栏、戳栏分离） |
| **合闸联锁服务**（联改主落点 2，甲） | `backend/drum_close_flow.py`（新） | `close_drum()`：先抢「超载合闸锁」→ `BEGIN IMMEDIATE` 单事务内复读未清报警+最近报警、过策略闸、插正式戳、置合闸运转、commit；异常 rollback（正式栏零新增）；finally 释放锁；提交后审计 |
| HTTP 主闸 | `app.py:13-29`（导入）、请求体 `DrumCloseBody/DrumClearAlarmBody/DrumLoadBody`、路由 `app.py:534-615` | `GET /api/drums`、`GET /api/drums/{id}`、`POST .../load`、`POST .../overload/clear`、`POST /api/drums/{id}/close`、`GET /api/drum/close-stamps`、`GET /api/drum/overload-locks`；转鼓域每请求独立连接以保证 HTTP 并发真实争用；写路由走 `identity.require(write=True)`，viewer 仍 401；`/api/meta` invariants 增列主链路 |
| **转鼓页**（主闸页，页序起手） | `frontend/js/views/drum.js`（新，239 行） | 事故指纹/夹具同窗横幅；台账表**「超载灯（报警栏）」与「合闸戳（正式栏）」两列分栏**；灯色与按钮禁用全部绑定服务端 `lamp/alarm_active/can_close`（`{{ drum.can_close ? '可合闸' : '禁合闸' }}`、`:disabled="... || !drum.can_close ..."`）；清除核验表单；正式合闸按钮；正式戳台账；跳转联锁页 |
| **联锁页**（第二核读页） | `frontend/js/views/interlock.js`（新，120 行） | 只读监核：主链路口径与甲边界说明、灯/戳分栏总览、`超载合闸锁`持有表（过滤 kind）、全量正式台账；**无 `BarkApi.drumClose`、无 `/close` 调用**，处置仅 `$emit('goto','drum')` 回转鼓页 |
| 壳与接线 | `frontend/index.html`（按 api→drum→interlock→…→app 顺序加两个 script）、`frontend/js/app.js:20-27`（默认页 `drum`，导航前三 `drum/interlock/dashboard`，注册两组件，内容区 v-if 链与 `@goto`）、`frontend/js/api.js`（`drums/drumDetail/drumLoad/drumClearAlarm/drumClose/drumStamps/drumOverloadLocks/locks`）、`frontend/css/tannbark.css`（红灯脉冲/绿灯、灯栏戳栏分屏、`.btn-danger` 等）、`frontend/js/views/dashboard.js`（总览增未清报警/正式戳/转鼓数卡与主链路提示，仅概览不替代主闸） |
| 夹具 | `fixtures/tb_f03_overload.json`（新） | 含 `case_id=tannbark-03`、事故指纹、夹具名、主链路、锁名、甲取舍、丙班事故机 `ZG-BING-03`（117.8% 超载、`ALM-OVL-BING-03` 未清除、分闸停转、零戳）与争用机 `ZG-RACE-01`（正常负荷） |
| 测试 | `tests/conftest.py`（新，每测临时库+装夹具）、`tests/tb_f03_overload.py`（7 测，甲）、`tests/tb_f03_mirage_gate.py`（6 测，乙侧真值闸/页接线/资源/登录核销）、`tests/tb_f03_race_load.py`（4 测，锁名常量/锁原子拒绝/并发双请求一成一拒/脚本存在） |
| 并发脚本 | `race_tb_f03_load.py`（新，273 行，可执行）+ 无扩展名启动器 `race_tb_f03_load` | 自启临时库+uvicorn 或 `--base-url` 对接常驻栈；先复现事故机 400 零新增与假绿投影，再屏障双请求争用 `ZG-RACE-01`；输出第二联分屏抄录；双成或闸失效则退出码 1 |
| 测试配置 | `pytest.ini` | `python_files` 增补 `tb_f03_*.py`，使裸 `pytest` 收得到工单点名测试（原 `test_*.py` 模式不含 `tb_` 前缀） |

**没有只改角标**：后端两个主服务（负荷/联锁）+ 锁争用 + 策略闸均有真实事务/锁/投影逻辑；页面灯色与按钮由服务端真值驱动；联锁页为只读复核而非代合入口。

---

## 五、救绿证据（对照 `tb_f03_overload` 与 `race_tb_f03_load`）

### 5.1 自动化测试

```bash
# 仓库 .venv（Python 3.11 + requirements）与系统 python3 -m pytest 均验证：
.venv/bin/pytest -q          # 23 passed, 3 warnings
python3 -m pytest -q         # 23 passed, 3 warnings
```

- 最终日志：`reports/tb_f03_final_pytest.log`
- 构成：原冒烟 6（全绿无回归）+ `tb_f03_overload.py` 7 + `tb_f03_mirage_gate.py` 6 + `tb_f03_race_load.py` 4 = **23 全过**。
- 关键断言实测：未清报警合闸抛 `RuleError` 且正式栏 0 行；三次重复拒绝仍 0 行；「联锁页」来源同样被拒；清除核验后恰好 1 行 `jia-same-tx` 戳并绑定已清报警；INSERT 失败代理注入下整体回滚 0 行；HTTP 400 含主链路、viewer 401；投影红灯 `can_close=false` 且 JSON 不含肯定式「可合闸」；转鼓页源码含 `drum.can_close ? '可合闸' : '禁合闸'` 与灯/戳分栏；联锁页无合闸写入；页序接线正确；ASGI 送达资源与登录可用；锁名常量精确；第二持锁者被拒；双线程并发恰好一成一拒、正式栏 1 行、锁释放。

### 5.2 并发双请求脚本（真实 HTTP，两模式均退出 0）

- 自启临时栈：`reports/race_tb_f03_load.log` → `SCRIPT_EXIT=0`
- 对接常驻 `http://127.0.0.1:13240`：`reports/race_tb_f03_load_live.log` → `LIVE_RACE_EXIT=0`

实测摘录（最终代码）：

```
[灯栏/戳栏] 事故机 ZG-BING-03（丙班）：lamp=red(超载报警未清除) alarm_active=True can_close=False latest_stamp=None
POST ZG-BING-03/close -> HTTP 400 | 转鼓超载报警未清除禁合闸运转：…禁止合闸运转转鼓（来源栏：race_tb_f03_load-事故复现）
  请求0 -> HTTP 400（被拒） err=转鼓已处于合闸运转状态，禁止重复合闸
  请求1 -> HTTP 200（成功） stamp=CLOSE-F03-ZG-RACE-01-20261204091708-91d941
  判定：绿 —— 恰好一成一拒，锁未双成，正式栏仅一行。
```

> 两次运行中败者分别在**状态层**（`已合闸` 重复闸）与**锁层**被拒，说明「锁原子抢占 + 事务内状态复读」双层兜底均生效；锁层原子互斥另由 `test_named_lock_atomically_rejects_second_holder` 确定性证明（第二 holder 收到「超载合闸锁双成被拦截…」）。

### 5.3 五页/全资源核销（真实常驻栈）

`reports/page_walkthrough.log`（全部 CHECKS PASSED）+ `reports/frontend_vm_check.log`（Node VM 执行两页组件方法，20/20 ✓）：

- **登录页（第五张，收工核销）**：`POST /api/login` tanner/viewer 均 200 发 token；SPA 首屏 `index.html #app` 含登录壳与默认演示账号提示，未改账号。
- **转鼓页（起手主闸）**：`GET /api/drums` 事故机红灯 `can_close=false`、无戳；事故合闸 400 主链路、正式栏 0；VM 核验自动选中 `ZG-BING-03`、doClose 错误携带主链路并上报、清除核验流程可用；送达的 `drum.js` 标记齐全。
- **联锁页（第二核）**：灯/戳分栏数据、`超载合闸锁` 过滤、正式台账；资源内无 `drumClose`/`/close`；VM 核验 goto `'drum'` 回转鼓页。
- **浸灰页**：本种子仓无独立「浸灰」视图（既有页面为入池/浸酸/封存/结批/检厚/库位/发运等）；浸灰工序以工艺手册第 3 步「浸灰脱毛：碱性工序，除去毛发，须控制膨胀度」存在并经 `/api/handbook` 与 `handbook.js` 资源核验可达。**未借邻题夹具、未新建邻题页面冒充**。
- **总览页**：`/api/dashboard` 含 `drum_overload_active=1、drum_close_stamps=0、drum_units=2`；`dashboard.js` 新增 f03 卡与主链路提示（仅概览，不替代通读）；`/api/meta` invariants 含主链路。
- 全部 12 个视图 JS 资源（含原 10 个 + drum/interlock）HTTP 200；所有 JS 经 `node --check` 语法通过。
- 常驻栈最终状态（`reports/uvicorn_13240_final.log`）：事故机 `red / can_close=False / 0 戳 / 分闸·停转`；争用机经脚本后 `green→合闸·运转 / 恰好 1 戳 CLOSE-F03-ZG-RACE-01-20261204091720-2ed7c9（boundary=jia-same-tx）`；`超载合闸锁`无残留持有。

---

## 六、交接第二联 · 分屏抄录

```
┌─────────────────────────────┬─────────────────────────────┬─────────────────────────────┐
│ 甲侧（tb_f03_overload）      │ 乙侧（tb_f03_mirage_gate）   │ 争用（tb_f03_race_load）     │
│ 指纹：报警未清仍增正式合闸行  │ 指纹：转鼓页把报警刷成可合闸 │ 指纹：超载合闸锁双成          │
│                             │ 假绿                         │                             │
│ 现场事故：丙班超载报警未清    │ 夹具同窗：超载未清却合闸运转  │ 锁名：超载合闸锁             │
│ 却合闸运转转鼓（ZG-BING-03） │                             │ 目标：ZG-RACE-01 双请求      │
│                             │ 投影 lamp=red、              │                             │
│ 实测：POST /close → 400      │ can_close=false、           │ 实测：并发 2 请求            │
│ 主链路拒绝；事务回滚；        │ close_label=禁合闸；         │ 一成 200 / 一拒 400；        │
│ drum_close_stamps 增量=0；   │ 页面按钮绑定服务端真值、      │ drum_close_stamps 恰 1 行； │
│ 转鼓仍分闸停转。             │ 无任何无条件假绿；源码与     │ 锁 UNIQUE+唯一 holder 原子    │
│ 结论：该指纹未发生（绿）。    │ 送达资源双测通过。           │ 抢占，败者 RuleError；        │
│ 口径：甲·同事务，失败零新增。 │ 结论：该指纹未发生（绿）。    │ 锁释放无残留。               │
│                             │ （页面真值闸，非乙落库路径）  │ 结论：双成未发生（绿）。      │
└─────────────────────────────┴─────────────────────────────┴─────────────────────────────┘
```

三句原话抄录（与工单逐字一致）：

- 甲侧：**「报警未清仍增正式合闸行」** → 救绿后断言为「未清报警下正式合闸行零新增」（`tests/tb_f03_overload.py`）。
- 乙侧：**「转鼓页把报警刷成可合闸假绿」** → 救绿后断言为「红灯投影 + `can_close=false`，页面只绑定真值」（`tests/tb_f03_mirage_gate.py`）。
- 争用：**「超载合闸锁双成」** → 救绿后断言为「并发双请求恰好一成一拒、正式栏一行」（`tests/tb_f03_race_load.py` + `race_tb_f03_load.py`）。

**一处绿灯不算收口**：本轮已联核锁争用服务（`drum_lock_flow`）与联锁页（`interlock.js` + `/api/mutex/locks`、`/api/drum/overload-locks`、正式台账），并以常驻栈 + 脚本双模式复核，而非只看转鼓页角标。

---

## 七、边界与合规声明

1. **写权限账号未改动**：仍为 `tanner / bark-demo`（工段长，可写）与 `viewer / bark-demo`（只读，写操作 401）；`users` 表与 `identity` 鉴权逻辑未改，新路由复用同一 `identity.require(write=True)`。
2. **库路径未改动**：`backend/store.py::db_path()` 仍为 `TANNBARK_DB` 环境变量或默认 `data/tannbark.db`；`Dockerfile`/`docker-compose.yml` 的 `TANNBARK_DB=/data/tannbark.db` 未改。本次本地核销因当前 shell 用户 `node` 对 root 属主的 `data/tannbark.db` 只读，按 README 既有机制用 `TANNBARK_DB=/tmp/tb_f03_runtime/tannbark.db` 另建可写运行库（同 seed + f03 夹具）；**仓库内被 gitignore 的 `data/tannbark.db` 与三份会话前已存在行尾改动的配置文件（`.dockerignore/.gitignore/docker-compose.yml`，非本次改动）均未由本单修改内容**。
3. **不借邻题夹具代过**：本事故只认 `fixtures/tb_f03_overload.json`「超载未清却合闸运转」；未引用任何其他题目的夹具或页面。
4. **流程合规**：三份测试 + 脚本先行、pytest 先红（`reports/tb_f03_red.log`），见红后才动服务源码；未跳过测试、未无测直线改；未只改一处救三红（三红分别由甲事务边界、页面真值闸、命名锁争用三组独立实现与测试覆盖）。
5. **灯与戳分栏、灯灭前不得借联锁页代合**：数据模型与页面均分栏；联锁页只读无合闸写入；来源栏 `channel="联锁页"` 的请求在服务端走同一甲闸被拒（有测试与 walkthrough 证据）。
6. **页序**：转鼓页起手（登录后默认页即 `drum`、导航首位）→ 再核联锁页 → 总览 → 手册浸灰工序 → 登录页收工核销。夜班核验以逐文件通读 + 服务/API 直测为准，未用总览步进代替通读。
7. 未执行 git commit/push（工单未要求）；全部改动留在工作区待收。

---

## 八、复跑手册

```bash
cd /workspace
# 1) 全量测试（仓库 .venv 已装依赖；系统 python3 亦可）
.venv/bin/pytest -q                      # 期望 23 passed
# 或：python3 -m pytest -q

# 2) 红灯证据（如需复现先红：删除/隐藏三个 backend/drum_*_flow.py 后跑点名三文件）
.venv/bin/pytest tests/tb_f03_overload.py tests/tb_f03_mirage_gate.py tests/tb_f03_race_load.py -q

# 3) 并发双请求脚本（自启临时栈，退出码 0 即绿）
.venv/bin/python race_tb_f03_load.py
# 或无扩展名入口：./race_tb_f03_load

# 4) 对接常驻栈（先起服务）
TANNBARK_DB=/tmp/tb_f03_runtime/tannbark.db .venv/bin/uvicorn app:app --host 127.0.0.1 --port 13240
.venv/bin/python race_tb_f03_load.py --base-url http://127.0.0.1:13240

# 5) 把 f03 夹具载入默认运行库（在对 data/tannbark.db 有写权限的用户/容器内执行；幂等）
.venv/bin/python - <<'PY'
from backend.store import connect, bootstrap
from backend.drum_load_flow import load_fixture
c = connect(); bootstrap(c); print(load_fixture(c)["fixture_name"]); c.close()
PY
```

证据索引：`reports/tb_f03_red.log`（红）、`reports/tb_f03_final_pytest.log`（23 绿）、`reports/race_tb_f03_load.log` 与 `reports/race_tb_f03_load_live.log`（争用双成未发生）、`reports/page_walkthrough.log`（五页 HTTP 核销）、`reports/frontend_vm_check.log`（页面逻辑 20 项）、`reports/uvicorn_13240_final.log`（常驻栈）。

**收工判定：转鼓负荷服务与合闸联锁服务已分属救绿（`tb_f03_overload` 对甲边界、`race_tb_f03_load` 对锁争用+联锁），锁争用服务与联锁页已联核，一处绿灯不等于收口——本单三指纹均有红→绿证据，准予交第二联。**
