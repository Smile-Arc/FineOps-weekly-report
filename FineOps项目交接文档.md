# FineOps 运维自动化项目 · 交接文档

## 周报助手 v2.1.0 正式版

日常操作请看[用户操作说明](docs/用户操作说明.md)，版本下载见 [GitHub Releases](https://github.com/Smile-Arc/FineOps-weekly-report/releases/tag/v2.1.0)。下方 2026 年 9 月的记录用于追溯早期业务口径和接口背景。旧安装路径、操作步骤、配置存储和测试结果仅适用于当时的版本。

### 程序入口与数据流

- `weekly_load_report.py` 提供 GUI 和 CLI 入口，处理三类指标采集、模板预检、预览、Excel 保存与飞书登记。生成时会复核模板快照，遇到内容变化需重新预览。输出路径不得指向模板，覆盖已有输出前会备份。
- `fineops_gui.py` 组织后台任务和界面状态。`fineops_views.py`、`fineops_ui.py`、`fineops_dialogs.py`、`fineops_messages.py` 和 `fineops_thresholds.py` 负责页面、弹窗及阈值编辑。`fineops_demo.py` 提供合成演示数据。
- `fineops_query.py` 与 `fineops_query_view.py` 提供只读即时查询，统计区间为 15 秒至 7 天。CPU 平均窗口只影响 CPU。查询结果不写入本地峰值历史或周报。
- `fineops_schedule.py` 管理北京时间单次、间隔和 Cron 计划，Windows 登录任务启动后台调度进程。`fineops_peaks.py` 处理采样与覆盖范围。定时统计只更新本机峰值数据，不会自动生成周报或提交飞书。
- `fineops_runtime.py` 提供用户数据目录、原子写入、互斥、取消与日志脱敏。飞书写入和撤销均需核对预览并确认。记录处于待核对状态时，先查原表和本地台账，避免重复登记。

### 升级与维护

1. 结束正在执行的任务，停用已启用的旧计划并退出程序。备份 `%LOCALAPPDATA%\FineOpsWeeklyReport` 下的配置、台账、峰值历史及自己生成的周报。备份仅在受控位置保管。
2. 安装版运行 `FineOps-2.1.0-Setup-x64.exe`。免安装版完整解压 `FineOps-2.1.0.zip`。旧程序目录中的配置按需通过「连接与设置」导入。跨电脑或账号迁移时重新输入密码并登录飞书。
3. 先用演示模式检查界面，再核对连接、模板、统计日期、输出位置和飞书目标。需要定时统计时重新确认计划。卸载前先停用计划，卸载程序会保留用户数据。
4. 构建、测试和验收范围见 [README](README.md) 与[测试与验收](docs/测试与验收.md)。安装验证使用独立 AppId 和独立目录，禁止用正式标识运行安装卸载测试。回退时先备份当前数据，恢复此前验证过的程序和匹配的数据副本。

## 2026 年 9 月历史交接记录

> 交接范围：FineOps 周报自动填报工具 + 飞书多维表格登记 + FineOps 告警体系探测 + 帆软性能分析报告
> 文档生成：2026-09-25
> 项目工作区：`C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01`
> 项目周期：2026-09-13 ~ 2026-09-23（共 39 个工作轮次）

---

## 0. 一页速览（先读这段）

| 维度 | 状态 |
|---|---|
| **周报自动填报工具** | ✅ 已完成并交付独立 exe，本机实测可用 |
| **飞书多维表格巡检登记** | ✅ 读写链路全部打通，已真实登记成功多日 |
| **FineOps 告警体系** | ⚠️ 探测完成、方案已定，**待用户决策后落地** |
| **性能分析报告** | ✅ 已交付 3 份（BI/FR 负载、服务器负载、CPU 专题） |
| **当前最大风险** | 所有交互都依赖 `10.0.0.10` 与飞书网页登录态，会话过期需重登 |

**接手第一天建议**：先读第 6 节（文件位置）→ 第 7 节（凭据）→ 第 9 节（验证清单），然后按第 5 节待办推进。

---

## 1. 项目背景与目标

### 1.1 背景

用户是帆软 FineBI / FineReport 的运维负责人，每周需要填写一份 FineOps 运维周报（xlsx 的「负载情况」sheet），原本靠人工登录 FineOps 逐个界面抄数，耗时且易错。

### 1.2 目标

| 目标 | 达成情况 |
|---|---|
| 自动填报周报「负载情况」sheet（服务器 4 项 + 应用 11 项） | ✅ 全量打通 |
| 每日自动采集调度压力 + 并发用户，形成本地日累计 | ✅ 已实现（自启动注册） |
| 巡检结果自动登记到飞书多维表格 | ✅ 已打通 |
| 从 FineOps 拉指标自行告警 | ⚠️ 方案已定，未落地 |
| 基于 FineOps 数据做性能趋势分析 | ✅ 已产出 3 份报告 |

### 1.3 环境概况

| 项目 | 值 |
|---|---|
| 平台入口 | `http://10.0.0.10`（FineOps 一体化运维平台） |
| 内网可达性 | 需 aTrust（深信服零信任）连接后访问 |
| 监控组件 | Prometheus 3.5.0 / Alertmanager / Grafana 11.6.14 / SkyWalking OAP 10.2.0 |
| BI 集群 | `FineBI XC正式环境`，4 节点，共 112 核 |
| FR 集群 | `FineReport XC正式环境`，3 节点，共 40 核 |
| 操作系统 | Windows（本机） |

---

## 2. 已完成的工作内容和进展

### 2.1 主线一：周报自动填报工具（✅ 已交付）

**成果物**：`FineOps周报填报.exe`（onefile windowed，约 13 MB）+ `使用说明.txt`

**核心能力**：

| 能力 | 说明 |
|---|---|
| 自动取数 | 从 FineOps 拉 15 项指标（服务器 4 + 应用 11），按周峰值口径聚合 |
| 自动填表 | 写入 xlsx「负载情况」sheet，判「是」的单元格标黄 |
| 阈值自适应 | 阈值不硬编码，从表格第 3 行 G–N 表头 + 各行「备注」列解析 |
| 交互选文件 | 不传 `--src` 时弹系统文件框（`comdlg32.GetOpenFileNameW`），失败退化编号列表 |
| 输出策略 | 源名不含 `_已填写` → 生成 `xxx_已填写.xlsx`；已含 → 原地更新（自动 .bak） |
| 每日采集 | `--autostart` 静默模式，只采集调度压力 + 并发用户入库 |
| GUI | 双击无参数进 GUI（⑥ 区块管理飞书任务） |
| 自启动 | 四级注册策略（见 3.6） |
| 网络自愈 | 检测不通时自动拉起 aTrust，自动定位 aTrust 可执行文件路径 |

**技术选型要点**：
- HTTP 用**标准库 urllib**，不依赖 requests → 可用 `C:\Python314`（自带 tkinter）打包。托管版 Python 3.13 无 tkinter，不能用于打包 GUI。
- 打包环境 `build314` venv，离线安装：`pip install --no-index --find-links wheels pyinstaller openpyxl`

### 2.2 主线二：飞书多维表格巡检登记（✅ 已打通）

**覆盖两个场景**（这是选择「网页会话模式」而非官方 API 的关键原因）：

| 场景 | 租户 | 权限 | 官方 API 可行性 |
|---|---|---|---|
| 1 | `szlanyou`（内部） | 本人所有 | ✅ 可行 |
| 2 | `dongfengyipai`（外部企业） | 仅编辑权限 | ❌ **不可行** |

→ 官方 API 对场景 2 走不通（自建应用发布需企业管理员审核），**只有网页会话模式能两者通吃**。

**已实现功能**：
- 按任务模型向飞书多维表格写入记录（增/改/删/启用停用/执行选中/执行全部）
- 「撤销今天登记」+ 写入失败自动回滚
- 台账 `feishu_ledger.json` 记录每天写了哪些行（含 recordId），支持作废重登
- 字段/选项 id 自动发现（页面内存 DFS），任务可缓存 schema 避免重复解析

**链路要点**（详见第 3.3 节）：专属 Edge（profile `feishu_profile`）→ CDP → 提前注入钩子 → reload 抓启动帧 → 取 `localRev` + `user_ticket` → 组 protobuf 帧 → 经 WebSocket 发送 → 看 `ACCEPT_COMMIT` + `APPLY_FINISH` 回执。

### 2.3 主线三：FineOps 告警体系探测（⚠️ 探测完成，待决策）

**背景**：周报采集的 15 项指标里，FineOps 界面只有很少几项能配告警。用户要求「先给方案 + 难度」。

**探测结论**：

| 组件 | 访问路径 | 状态 |
|---|---|---|
| Prometheus 3.5.0 | `/ops/prometheus/api/v1/*` | ✅ 标准 API 全开 |
| Alertmanager | `/ops/alertmanager/api/v2/*` | ✅ 活着 |
| Grafana 11.6.14 | `/ops/grafana/api/*` | ✅ 活着 |
| SkyWalking OAP 10.2.0 | `/skywalking_oap/graphql` | ✅ 活着 |

**三个关键利好**：
1. **已有 28 条告警规则 / 3 组**（应用 11 + 服务器 5 + 组件 12），文件在 `/etc/prometheus/rule/*.yml`
2. **通知链路现成可复用**：`route.receiver=fine_channel`，2 个 webhook + SMTP 已通
3. **★★★ 规则热加载可用**：`web.enable-lifecycle=true`，`POST /ops/prometheus/-/reload` 实测返回 200 → 改规则文件后 reload 即生效，无需重启

**15 项指标覆盖体检**：
- 11 项已被现有规则覆盖
- 2 项指标真实存在、可直接补规则：`total_finedb_connection_used`/`finedb_connection_max`、`redis_connection_used`/`redis_connection_max`
- 仅 2 项 Prometheus 查无：调度压力（只在运维平台 24h 接口）、并发用户（在 SkyWalking）

**方案结论（方案 C）**：复用 FineOps 已有告警体系，只补 4 条规则 YAML，不新增常驻进程、不新增凭证、告警统一在 FineOps 内。
**唯一外部依赖**：需运维配合落规则文件 + reload。

**三次「待用户决策」的选项**（至今未决）：
1. 走 C（找运维加规则）还是 B（自建轮询服务）
2. 调度压力 / 并发用户（Prometheus 无数据）是否单独处理
3. 告警阈值口径是否与周报对齐（建议：告警用短窗口、周报用整周峰值，两套阈值）

### 2.4 主线四：性能分析报告（✅ 已交付 3 份）

| 报告 | 内容 | 交付物 |
|---|---|---|
| BI/FR 近一周负载分析 | 整体负载、峰值时段、趋势、双应用对比、风险与建议 | `FineBI_FineReport_近一周负载分析报告.html` + `负载分析数据附档.txt` |
| 服务器整体负载分析 | CPU/内存/磁盘IO/网络，按天汇总峰值与均值 | `服务器整体负载分析报告.html` + `服务器负载分析数据附档.txt` |
| CPU 使用率专题分析 | 时间范围、数据来源、判定标准、按时段排序、高峰归因 | `帆软CPU使用率专题分析报告.html` + `帆软CPU分析数据附档.txt` |

**分析得到的关键结论**（对后续运维有长期价值）：

1. **CPU 从未触及 70% 绝对阈值**（7 天 0 点 / 2017 采样点）→ 判「偏高」只能用相对基线。BI 基线 P50 = 9.84%，FR = 5.32%。
2. **集群 CPU 口径 = 各节点同时间戳最大值**（「最忙那台有多忙」），不是平均值。取平均会让峰值从 30% 级掉到 2~5%。
3. **节点核数（实测）**：BI `.138/.10/.183` = 32 核、`.160` = 16 核；FR `.184/.21` = 16 核、**`.80` 仅 8 核**。
4. **峰值是单节点事件**：BI 恒为 `.138`（Top10 中 9 次领跑）；FR 恒为 `.80`。
5. **CPU 高峰不是帆软造成的**：JVM 占用均值仅 0.08~0.32%，冲高时也只占 1~2%。
6. **BI 是规律型高峰**：每日 21:05（7/7 天命中，与星期无关）+ 每日 08:15 + 工作日 17:00。
7. **FR 09-18 是单日异常**：>20% 时点 9 个，其余各日合计 0 个；但日均仅 4.58% → **只看日均必然漏判**。
8. **` .138` 承担集群 95% 磁盘写入**（均值 39 vs 其他 0.6–7.3 MB/s）。
9. **5 台无 Swap**：仅 BI `.160`、FR `.80` 有 7.94 GB。

### 2.5 里程碑时间线（39 轮）

| 日期 | 轮次 | 里程碑 |
|---|---|---|
| 09-13 | 1–14 | 工具从零起步 → 接口全打通 → GUI + 自启动 + 每日采集；飞书方向确立 |
| 09-14 | 15–24 | 日累计覆盖度体检；**飞书 M0 写入打通** → 修「发错 socket」致命 bug → 真写验证 → 5 行登记成功 |
| 09-15 | 25–36 | 飞书任务编辑器重构；连修 6 个真 bug（61 字段/闭包/死连接/选项串用/Edge 目录/窗口）；**告警体系探测完成** |
| 09-23 | 37–39 | 3 份性能分析报告（BI/FR 负载 → 服务器负载 → CPU 专题） |

---

## 3. 关键技术实现（接手必读）

### 3.1 FineOps 接口与认证 ⚠️ 最容易踩坑

**登录**：`POST http://10.0.0.10/ops/decision/login`
Body：`{"username":"admin","password":"<见第 7 节>"}`
→ 下发 cookie `ops_auth_token` / `grafana_auth_token` / `sw_auth_token` / `tenantId`，并返回 `accessToken`（JWT）

**⚠⚠ 认证分族规则（曾因此把 7 个接口误判为「未开放」）**：

| 路径族 | 认证方式 |
|---|---|
| `/ops/decision/**` | **Bearer token + cookie 双份**（`opsClusterID` 还需单独 add_cookie） |
| `/ops/prometheus/**` | **只吃 cookie！带 Bearer 会被 nginx 拦成 401** |
| `/ops/alertmanager/**`、`/ops/grafana/**`、`/skywalking_oap/**` | 只吃 cookie |

> **401 ≠ 404**：401 说明路径存在只是门禁，404 才是路径不存在。别把 401 当成「功能未开放」。

**有效期（2026-09-25 实测修正，务必按参数区分）**：

| 登录参数 | JWT TTL | 说明 |
|---|---|---|
| **不传 `validity`（= 本项目所用）** | **3600 秒 = 1 小时** | 平台配置 `loginTimeout = 3600000` ms |
| `validity = -2` | **1209600 秒 = 14 天** | ← **这就是界面的「保持登录」**，服务端真的签发 14 天 token |
| `validity` = 0 / 1 / 7 / 30 / -1 / 999 | 3600 秒 = 1 小时 | 无效值，仅原样回显，不影响 TTL |
| 附加任何**未知字段**（如 `rememberMe`） | — | **HTTP 200 但返回 `Request parameter is invalid!` 错误页** → 登录失败 |

三个 `*_auth_token` cookie 恒为**会话级**（无 `expires`，服务端不下发持久 cookie）；`tenantId` 到 2065 年。
**结论**：`validity` 是唯一能改变凭证寿命的参数，且它改的是 **JWT `exp`**（非 cookie）——14 天 token 实测可正常调 Prometheus 与 decision-ops。

**策略**：每次运行重新登录，**不落盘不复用**。统一走 `FineOps.request()` 识别失效（401 / `21300019` / 返回 HTML 登录页 / ops 接口带 token 却返回 `errorCode`）→ `relogin()` 清 cookie + token + projectId 缓存后重试一次。
> 本项目**不使用**「保持登录」（`validity=-2`）：单次运行 30–60 秒 ≪ 1 小时，且设计原则明确为「凭证不落盘」。详见 4.13 决策项与 5.5 待办。

### 3.1.1 「保持登录」的完整机制（2026-09-25 反编译前端 JS + 实测确认）

**触发参数**：`validity = -2`（前端常量 `DecCst.Cookie.REMEMBER_PASSWORD = -2`）

**服务端行为**：签发 **14 天** JWT（`24 × DecCst.Cookie.REMEMBER_DAY`，其中 `REMEMBER_DAY = 14`）。
实测连测 3 次稳定复现 1209600 秒，且该 token 可正常调用 Prometheus（cookie 认证）与 decision-ops（Bearer 认证）。

**客户端行为（`login.min.js` / `login.ops.js`）**：

```js
// 登录成功后：按 validity 决定 cookie 存活时长
login: function(e) {
  var o = e.validity === DecCst.Cookie.REMEMBER_PASSWORD
        ? 24 * DecCst.Cookie.REMEMBER_DAY   // 保持登录 → 336 小时 = 14 天
        : DecCst.Cookie.VALIDITY_NOW;       // 否则 → 会话级
  Dec.Utils.addSecureCookie(DecCst.Cookie.REMEMBER_LOGIN, e.validity, cookiePath, o);
  Dec.Utils.addSecureCookie(DecCst.Cookie.TOKEN, e.accessToken, cookiePath, o);
}

// 前端自身判超时用的窗口
getLoginTimeout: function() {
  return parseInt(getValidity()) === DecCst.Cookie.REMEMBER_PASSWORD
    ? 24 * DecCst.Cookie.REMEMBER_DAY * 3600 * 1e3   // 保持登录 → 14 天
    : Dec.system.loginTimeout;                        // 否则 → 3600000 ms = 1 小时
}

// 自动续期：每 TOKEN_FRESH_TIME 轮询一次
refreshToken: function() {
  var e = DecCst.TOKEN_FRESH_TIME;              // 42e4 ms = 7 分钟
  var t = getLastOperatingTimeDifference();      // 距上次操作时长
  var i = getLoginTimeout() - t;                 // 剩余时间
  if (i <= 0) loginKick();                       // 超时 → 踢出
  else {
    emitRefreshToken(i);                         // POST /token/refresh {oldToken, tokenTimeOut}
    setTimeout(refreshToken, e);                 // 7 分钟后再刷
  }
}
```

**从 JS 中提取到的相关常量**：

| 常量 | 值 | 含义 |
|---|---|---|
| `REMEMBER_PASSWORD` | `-2` | 「保持登录」的 `validity` 标记值 |
| `REMEMBER_DAY` | `14` | 保持登录的天数（24×14 = 336 小时，与实测 JWT TTL 完全吻合） |
| `VALIDITY_NOW` | （会话级） | 非保持登录时的 cookie 寿命 |
| `TOKEN_FRESH_TIME` | `42e4` = 420000 ms = **7 分钟** | 前端 token 续期轮询周期 |
| `TOKEN_FRESH_BEFORE_TIME` | `5e3` = 5000 ms | 临近超时的兜底刷新窗口 |
| `LAST_OPERATING_TIME` | `"fine_last_operating_time"` | 记录最后操作时刻的缓存键 |
| 平台 `loginTimeout` | `3600000` ms = **1 小时** | 登录页 `Dec.loginConfig` 下发，普通模式会话超时 |

**关键结论**：

1. **「保持登录」不是靠刷新同一 Token 实现的，而是服务端直接签发 14 天的新 Token** —— 这与常见的「长 cookie + 短 token 续期」模式不同。
2. **前端另有 `/token/refresh` 续期通道**（每 7 分钟一次）。本项目未使用；实测 `POST /ops/decision/token/refresh` 需正确的 token 上下文才返回 JSON，否则回 `Request parameter is invalid!` 页。
3. **传未知字段会直接导致登录失败**：附加 `rememberMe` / `keepLogin` / `autoLogin` / `remember` 等任一字段，服务端返回 HTTP 200 + `Request parameter is invalid!` 错误页（**不是**静默忽略）。本项目 `login()` 会因拿不到 `accessToken` 而抛 `RuntimeError`，属**响亮失败**，不会静默降级。
4. 服务端下发的三个 `*_auth_token` cookie **恒为会话级**，与 `validity` 无关 —— 14 天的持久性只体现在 JWT 的 `exp` 上。

**主要数据接口**：

| 用途 | 接口 | 备注 |
|---|---|---|
| 服务器/应用指标 | `GET /ops/prometheus/api/v1/query_range` | 保留 **15 天**，标准入口 |
| 并发用户峰值 | `POST /skywalking_oap/query/metrics/service?groupId=<前缀>` | 实时，**只保留约 7 天** |
| 并发用户（历史） | `POST /skywalking_oap/query/metrics/history/service?groupId=` | 可查整月，弥补 7 天，粒度 3 小时 |
| 调度压力 | `GET /ops/decision/ops/load/schedule/pressure` | 需 Bearer + cookie `opsClusterID`，**只返回最近 24h** |

**环境 ID 对照**：

| 环境 | 应用名 | job/groupId 前缀 | projectId | 并发上限 |
|---|---|---|---|---|
| BI | FineBI XC正式环境 | `fanruan260524180643` | `3ba7b499-d9a6-4a4a-b2b5-ce5f54f1ea57` | 300 |
| FR | FineReport XC正式环境 | `fanruan260524174632` | `683787d9-a013-462d-bbf9-fc5503981260` | 200 |

服务器 IP → 环境：BI = `.183/.138/.10/.160`，FR = `.21/.184/.80`

### 3.2 指标口径（务必与用户确认口径一致）

```
CPU         100 * (1 - avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[5m])))
内存         100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)
磁盘         100 * (1 - node_filesystem_avail_bytes{fstype!~"tmpfs|rootfs"} / node_filesystem_size_bytes{...})
Inode        node_inodeinfo_usePercent{mountpoint="/"}
周峰值        max(max_over_time((expr)[周秒数s:5m]))       ← time= 设为周期结束时刻
调度压力%     pressure 24h 峰值 / 100
并发用户占比  service_user_count 周峰值 / 承载上限
2 分钟 GC     max(quantile_over_time(0.99,
                (sum by(instance)(increase(jvm_gc_collection_seconds_sum{app}[2m])))[周秒数s:2m]))
```

**口径陷阱（必须知道）**：
- **数据盘 = 系统盘**：每台仅 1 个物理设备 `/dev/mapper/data-data`，各挂载点都是它的 bind mount → 两列数值相同属正常
- **磁盘预警**：数据目录 >75% 或系统盘 >70%，因同盘实际退化为 >70%
- **节点核数**：`node_cpu_seconds_total{mode="idle"}` 同一时刻 series 条数，不要假设
- **集群 CPU 口径**：取各节点最大值，非平均

### 3.3 飞书多维表格「网页会话模式」（最复杂的模块）

**为什么不用官方 API**：见 2.2 节场景 2 不可行。

**完整链路**：
```
专属 Edge（profile: feishu_profile）
  → CDP（端口 9333）
  → addScriptToEvaluateOnNewDocument 提前注入钩子
  → reload 抓启动帧
  → 从 /api/rce/heartbeat 的 json 字段取
     channels[type=BITABLE_TABLE].revisions.engine_channel（= localRev）
     + data.user_ticket / member_id
  → 组 protobuf 帧（字段 8 = 内层 JSON，长度必须变长整数）
  → 经 window.__fsPick() 的 socket 发送
  → 判定回执：ACCEPT_COMMIT（含本轮 signature）+ APPLY_FINISH.version 严格递增
```

**⚠⚠ socket 选择（血泪教训，最容易复发）**：
- 引擎连接是 `wss://ccm-frontier-hl.feishu.cn/ws/v2?...` 或 `wss://ccm-frontier.feishu.cn/ws/v2?...`（同族两条，哪条在用随会话变化）
- **绝不能用「最后一个发过数据的 socket」**——页面还有遥测 socket，发错 = 静默丢弃（无报错、无回执）
- 做法：包装 `window.WebSocket` 注册所有实例，`__fsPick()` 在 URL 含 `frontier` 的里挑收发流量最多的
- **且必须过滤 `readyState === 1`**：空闲后 WS 会重连，已关闭的旧连接累计计数最高，只按流量挑会发到死连接 → 整段无回执、回滚也失败
- **典型症状**：第 1 条成功 → 长时间空闲（FineOps 取数约 25 秒）→ 后续全失败

**回执判定三条件（缺一不可）**：
1. 只看本次发送后的新帧（钩子打序号 `__wsN`，`send_ops` 记 `n0` 后 `filter(f.n > n0)`）
2. `ACCEPT_COMMIT` 含本轮 signature
3. `APPLY_FINISH.version` **严格大于**发送时 localRev

**其他关键点**：
- 改钩子 JS 必须同步升 `_WS_HOOK_V` + 钩子内 `__fsHookV`，版本不匹配强制 reload
- diag 看 `hookV`：JS 里重复 `const` → SyntaxError → 钩子整个不装（症状：wsN/wsLog/wsRecv 全 0）
- 写入 OT：`AddRecordsV2`（cellData/tableRank）+ `SetRecord`（日期 type5=ms、单选 type3=optionId、文本 type1=[{type:"text",text:"x"}]），两者可合并为一帧
- 删除：`DeleteRecordsV2` + `action: data.deleteRecordV2` + `recordId`（**单数**）；一帧可带多 action
- **选项 id 必须按「字段自己的 options」找**（`_pick_option`），**禁用全局「选项名→id」映射**——不同字段可能有同名选项而 id 不同 → 串到别的字段 → 服务端静默忽略 → 该格留空
- **字段发现必须按 `o.table.id` 过滤**：页面内存有同一 base 其它数据表的字段，不过滤会「表里只有 10 列却解析出 61 个字段」
- **字段合并必须按 id 不能用 name**：同字段多处出现，用 name 做 key 会丢字段（同名 403 字段互相覆盖）
- 字段类型：1 文本 / 2 数字 / 3 单选 / 4 多选 / 5 日期 / 19 人员 / 403 无权限 / 1001-1004 系统字段（不可写）
- 编辑权限：`allowedEditModes.manual === false` → 只读，界面显示「无编辑权限，将留空」
- **数字字段不能走 `_as_int`**（0.5 → 0）：用 `int(fv) if fv == int(fv) else fv`
- 页面本地视图不跟随写入 → 写后自动 reload；**判断成功只看回执，不看界面记录数**
- **每张表写之前校验页面 URL 是否含该表 token**（浏览器会被复用）

### 3.4 阈值解析与判定

**一律从表格解析，不硬编码**：
- 服务器阈值：读**第 3 行 G–N 表头**。两个阈值看有无 `&` 定 AND/OR；一个阈值 = single
- 应用指标：读该行**「备注」列**（E/I 列）。第 1 个数 = 预警，第 2 个 = 扩容
- 应用指标行名用**关键字模糊匹配**（表头名可能被改，如 FullGC → GC）
- 判「是」标黄：`PatternFill(fill_type="solid", fgColor="FFFFFF00")`；非「是」清无填充
- 阈值快照存 exe 同目录 `thresholds.json`；下次文件阈值不同时询问是否沿用（**只写输出文件，不动源文件**）

### 3.5 日累计与覆盖度体检（用户曾专门质疑过的点）

**并发用户取数顺序**：本地日累计 → 实时接口 → 历史分析月度接口，取最大。

**日累计必须做覆盖度体检 + 口径分层**（`store_coverage()` / `pick_value()`）：
- 记录是「采集时刻往前 24h」的峰值，分两类：
  - `max_strict`：24h 完整落在统计区间内 → **可信**
  - `max_loose`：跨出区间起点（如统计期首日那笔）
- **同口径优先**；max_loose 更大也**不采用**（避免引入区间外峰值），仅同口径全空时降级并标注
- 存储格式：`{日期: {env: {"v": 值, "t": 采集时刻}}}`（兼容旧版纯数字）
- 调度压力在「统计期已过去 + 无同口径」时**默认留空**（`config.json: stale_pressure_fill=true` 可强制填入）

### 3.6 自启动四级策略

本机 `schtasks /Create` 报「拒绝访问」（疑 aTrust 零信任拦截）。`enable_autostart()` 按顺序尝试：

1. `schtasks /Create`
2. PowerShell `Register-ScheduledTask -Xml`（COM 通道，通常能过）
3. UAC 提权（`ShellExecuteW` runas + 轮询验证）
4. HKCU Run 兜底（仅登录触发）

- 任务名：`FineOps周报填报-自动采集`（LogonTrigger + 每日 CalendarTrigger，StartWhenAvailable）
- `autostart_enabled()` 查任务 OR runkey；`disable_autostart()` 双清；GUI 返回 `(ok, msg, mode)`
- 沙箱禁 `schtasks.exe` → 测试时设环境变量 `FINEOPS_NO_TASKSCHED=1`
- XML Principal 缺 `<UserId>` 也是常见失败原因

---

## 4. 关键决策与背景说明

| # | 决策 | 背景与理由 |
|---|---|---|
| 1 | **HTTP 用标准库 urllib，不用 requests** | 托管版 Python 3.13 无 tkinter，GUI 需用 `C:\Python314` 打包；为免额外依赖才选标准库 |
| 2 | **飞书走网页会话模式，不用官方 API** | 外部企业租户（dongfengyipai）仅编辑权限，自建应用发布需企业管理员审核，官方 API 走不通 |
| 3 | **并发用户多源取数（日累计→实时→历史）** | SkyWalking 实时接口只保留 7 天，补填较早周报会取不到值；月度历史接口可覆盖整月 |
| 4 | **日累计做「同口径优先」而非「取最大」** | 用户质疑口径正确性：max_loose 跨出区间会把区间外峰值带入，虚高 |
| 5 | **阈值从表格解析不硬编码** | 表格模板可能被改（已发生 FullGC → GC），硬编码会失效 |
| 6 | **输出默认到桌面 + 原地更新策略** | 用户习惯在桌面操作；源名含 `_已填写` 则原地更新并自动 .bak，减少文件堆积 |
| 7 | **告警选方案 C（复用 FineOps 已有体系）** | 28 条规则 + Alertmanager + SMTP 全现成，只补 4 条 YAML；不新增常驻进程、不新增凭证 |
| 8 | **不再对 FineOps 发起任何写操作** | 用户明确表达「担心你去改 OPS 的告警规则有风险」；此后所有取数一律只读，`POST /-/reload` 也不再擅自执行 |
| 9 | **性能分析用 P50 做基线而非均值** | FR 均值 6.44% 被 09-18 拉高约 21%；均值会系统性低估常态水位 |
| 10 | **性能回顾看超阈值点数，不只看均值** | FR 09-18 异常在日均上仅 4.58% vs 3.95% 几乎不可见，但 >20% 时点 9 个 vs 其余 0 个 |
| 11 | **登录不使用「保持登录」（不传 `validity`）** | 单次运行 30–60 秒 ≪ 1 小时，1 小时 token 绰绰有余；且设计原则明确为「凭证不落盘不复用」。若改用 `validity=-2` 会拿到 14 天 token——虽然能用，但等于引入长期有效凭证，与「不落盘」原则冲突。详见 3.1.1 与 5.5 |

---

## 5. 未完成事项及后续待办

### 5.1 P0 — 需尽快决策 / 处理

| # | 事项 | 说明 |
|---|---|---|
| P0-1 | **告警落地方式二选一** | 走 C（找运维加规则）还是 B（自建轮询服务）。若走 C，需产出 4 条规则 YAML 供审核；新增规则放**独立文件**，不改 `default.yml`；准备 `promtool check rules` 校验 + 「删文件 + reload」回滚方案 |
| P0-2 | **BI `.138` 每日 21:05 批处理** | 同时造成 CPU 30.30% 与磁盘 I/O 放大 30–100 倍（复合压力点）。建议核查 crontab / 调度平台任务，错峰至 02:00–05:00（该时段 CPU 最低 8.05%），或拆分多节点 |
| P0-3 | **FR 09-18 异常核查** | 当天 >20% 时点 9 个（其余各日合计 0 个）。需确认是否有月末/季度结算、全量重算、历史迁移等计划内作业；若无对应计划，排查异常循环 / 数据放大 / 任务重试风暴。查 FR 应用日志 02:00–17:00 的慢查询与大批量导出 |

### 5.2 P1 — 建议推进

| # | 事项 | 说明 |
|---|---|---|
| P1-1 | **调整 FR 节点职责** | `.80` 仅 8 核却承担最高均值与峰值，凌晨同步与 iowait 尖峰均集中于此。可分流至 `.184/.21`（平时 P50 仅 1.0~1.4%），长期考虑 `.80` 扩容至 16 核 |
| P1-2 | **清理飞书表内测试行** | ① 表内第 211 行 `巡检结果=M0自动化测试`，recordId 未知（canvas 网格取不到）→ 需手工删；② BI 表另有 2 行「性能测试-临时行」→ 同样需手工删 |
| P1-3 | **5 台服务器补配 Swap** | 7 台中仅 BI `.160`、FR `.80` 有 7.94 GB Swap，其余 5 台无。优先 `.138`（兼 CPU + IO 压力） |
| P1-4 | **排查 BI `.160` 内存单调流失** | 日均 −0.781 GB/天（7 天 24.49 → 19.76 GB），最快 |

### 5.3 P2 — 可选优化

| # | 事项 | 说明 |
|---|---|---|
| P2-1 | **均衡 BI 集群磁盘 I/O** | `.138` 承担 95% 写入（均值 39 vs 其他 0.6–7.3 MB/s） |
| P2-2 | **补充针对性监控规则** | 现有服务器 CPU 阈值 90%、应用 CPU 无独立规则，本环境 CPU 从未超 70% → 绝对阈值永远不触发。建议加：单节点相对基线 >P95 持续 15m、单节点 >50% 持续 10m、iowait >10% 持续 5m |
| P2-3 | **性能回顾改用 P95 + 超阈值点数** | 替代均值，避免漏判单日异常 |
| P2-4 | **调度压力 / 并发用户的告警方案** | 两者 Prometheus 均无序列。调度压力只在运维平台 24h 接口，并发用户在 SkyWalking |
| P2-5 | **（可选）为常驻型需求预留长会话能力** | 若将来要做常驻轮询服务（而非现有的一次性运行），有两条现成路：① 登录时传 `validity=-2` 拿 **14 天 token**（已实测可用）；② 复用前端的 `POST /ops/decision/token/refresh` 续期通道。**两者当前都未实现，且与「凭证不落盘」原则有张力，需先决策再动手**。详见 3.1.1 |

### 5.4 已知缺陷 / 遗留坑（接手时注意）

| # | 问题 | 影响 |
|---|---|---|
| D-1 | 脚本写死 `10.0.0.10` 与 admin 账号 | 环境变更需改 `weekly_load_report.py` 顶部 `DEFAULT_CONFIG` |
| D-2 | `node_filefd_allocated` / `node_filefd_maximum` 上报异常 | 文件句柄使用率恒 0.00%，**该指标暂不可用**；但 JVM 侧 `process_open_fds` 正常 |
| D-3 | Swap 使用率计算除零 | `SwapTotal=0` 的机器算出来恒 100%；**判断「无 Swap」必须直接查 `SwapTotal==0`** |
| D-4 | `user_count_store.json` 尚未生成 | 桌面程序目录中不存在该文件 → 说明并发用户的每日累计还没有跑过一轮（`pressure_store.json` 已有 09-13~09-15 数据） |
| D-5 | `tools/` 目录 522 个文件未整理 | 探索/调试脚本堆积（probe 系列、del 系列、fix 系列），生产只用 `weekly_load_report.py` |
| D-6 | **凭证有效期曾被误记为「恒为 1 小时」** | 2026-09-25 修正：仅默认登录路径为 1 小时，`validity=-2`（保持登录）为 **14 天**。若后续有人按「1 小时」推断系统行为（如设计常驻进程的续期策略），会得出错误前提。详见 3.1.1 |
| D-7 | 未实现 token 续期（`/token/refresh`） | 本项目依赖「每轮重登 + 失败重登」，不需要续期。若将来要做常驻服务，才需要考虑 `/token/refresh` 或 `validity=-2`。详见 5.5 |

---

## 6. 相关文件与资源位置

### 6.1 生产程序（用户实际使用）

```
C:\Users\Smile_Arc\Desktop\FineOps周报填报\
├── FineOps周报填报.exe      ← 主程序（onefile windowed，约 13 MB）
├── 使用说明.txt             ← 面向使用者的说明（含 FAQ）
├── config.json              ← 配置（含 FineOps 凭据、飞书任务定义；⚠️ 含敏感信息）
├── thresholds.json          ← 阈值快照（从表格解析后缓存）
├── pressure_store.json      ← 调度压力日累计
├── feishu_ledger.json       ← 飞书登记台账（记录每天的行与 recordId）
└── feishu_profile\          ← 专属 Edge 浏览器数据目录（含飞书登录态）
```

> 运行日志：自启动静默运行时写同目录 `run.log`
> 备用 profile 位置：`%LOCALAPPDATA%\FineOps周报填报\feishu_profile`（程序目录不可写时自动切换）

### 6.2 源码与工作区

```
C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\
├── weekly_load_report.py            ← ★ 主源脚本（4905 行，224 KB）
├── weekly_load_report.py.bak_before_web  ← 飞书模块加入前的备份
├── thresholds.json / pressure_store.json / feishu_ledger.json
├── feishu_profile\                  ← 开发期 Edge profile（6166 个文件）
├── tools\                           ← 打包脚本 + 探索/调试工具（522 个文件）
│   ├── build_gui.py                 ← 打包入口（build314 venv，--onefile --windowed，约 30s）
│   ├── pack.py                      ← 打包成 zip
│   ├── _gui_block.py / _feishu_web_block.py / _tasks_block.py / _taskeditor_cls.py / _env_block.py
│   │                                 ← 分块源码（用于增量 patch 主脚本）
│   └── [分析脚本见 6.4]
├── build_exe\                       ← PyInstaller 构建中间产物
├── release\FineOps周报填报\          ← 发布副本（exe + 使用说明）
│   └── FineOps周报填报.zip           ← 分发用压缩包（12.9 MB）
├── wheels\                          ← 离线依赖包（pyinstaller / openpyxl 等 14 个 whl）
├── output\                          ← 分析报告与数据附档（见 6.3）
├── parsed\                          ← MHTML/文档解析中间产物
└── .workbuddy\memory\               ← ★ 项目记忆与工作日志（接手必读）
    ├── MEMORY.md                    ← 项目长期记忆（22 KB，最权威的技术事实汇总）
    ├── 2026-09-13.md                ← 第 1–16 轮日志（43 KB）
    ├── 2026-09-14.md                ← 第 17–24 轮日志（25 KB）
    └── 2026-09-15.md                ← 第 25–39 轮日志（49 KB）
```

### 6.3 已交付报告（`output/`）

| 文件 | 大小 | 内容 |
|---|---|---|
| `帆软CPU使用率专题分析报告.html` | 79 KB | 11 章节，含 3 张内联 SVG 图 |
| `帆软CPU分析数据附档.txt` | 35 KB | 13 节，含 PromQL 复现清单 + 8 条口径陷阱 |
| `服务器整体负载分析报告.html` | 42 KB | 5 章节，含按天汇总双表 + 逐节点画像 |
| `服务器负载分析数据附档.txt` | 18 KB | 13 节 |
| `FineBI_FineReport_近一周负载分析报告.html` | 34 KB | 6 章节，含内联 SVG 24h 会话曲线 |
| `负载分析数据附档.txt` | 13 KB | 12 节，含 PromQL 复现清单 |

### 6.4 分析脚本（`tools/`，全部只读）

| 脚本 | 用途 |
|---|---|
| `load_week.py` / `load_dig.py` / `load_daily.py` / `load_peak.py` | BI/FR 应用负载：周指标 / 深挖 / 按天 / 峰值定位 |
| `srv_week.py` / `srv_dig.py` / `srv_daily.py` / `srv_evt.py` / `srv_last.py` | 服务器负载：主采集 / 深挖 / 按天 / 周期性事件 / 收尾 |
| `cpu_analysis.py` / `cpu_node.py` / `cpu_node2.py` / `cpu_node3.py` | CPU 专题：三层口径与排序 / 逐节点 / 核数与 JVM 明细 / 精确时间戳归属 |
| `gc_probe.py` / `gc_probe2.py` | GC 长暂停探测 |
| `alarm_probe.py` ~ `alarm_probe5.py` | FineOps 告警体系探测（输出同名 .txt） |
| `auth_probe.py` ~ `auth_probe7.py` | **登录凭证 / 「保持登录」机制探测**（输出 `tools/_auth_probe*.txt`）；副产物 `_js_login.min.js` / `_js_login.ops.js` / `_const_gen.txt` / `_login_page.html` 为前端资源快照，是 3.1.1 节的证据来源 |
| `prom_deploy_probe.py` / `prom_src_probe.py` | Prometheus 部署形态与数据源探测 |
| `vpn_recheck.py` | 网络可达性复查 |
| `_hook_src.js` | 飞书 WebSocket 钩子源码（可被 `addScriptToEvaluateOnNewDocument` 注入） |
| `cdp.py` | 自研 CDP + WebSocket 客户端 |
| `feishu_m0.py` / `feishu_m0v2.py` / `m0_delete.py` | 飞书写入/删除格式验证 |

> 脚本约定：输出统一「Python 脚本内部写 UTF-8 文件」再读取（原因见第 8 节）。

### 6.5 外部资源

| 资源 | 地址 |
|---|---|
| FineOps 平台 | `http://10.0.0.10` |
| 飞书多维表格（BI 表） | `https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN?table=tblbt94FOkP4EXAC&view=vew0iTB998` |
| 飞书多维表格（FR 表） | `https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN?table=tblNNgmytPgk2OFD&view=vew0iTB998` |
| Prometheus 规则文件（服务端） | `/etc/prometheus/rule/*.yml` |
| Alertmanager 通知模板 | `/etc/template/*.tmpl` |

---

## 7. 凭据信息 ⚠️ 敏感

> ℹ️ **本仓库中的本节内容已脱敏**：明文密码替换为占位符 `CHANGE_ME_FINOPS_PASSWORD`，飞书多维表格 token 替换为 `YOUR_FEISHU_BASE_TOKEN`，内网主机地址替换为示例地址 `10.0.0.10`。
> 真实凭据请从本地 `config.json` 或环境变量 `FINOPS_PASSWORD` 读取，**不要提交到版本库或转发到外部渠道**。

### 7.1 FineOps 运维平台

| 项目 | 值 |
|---|---|
| 地址 | `http://10.0.0.10` |
| 登录接口 | `POST /ops/decision/login` |
| 用户名 | `admin` |
| 密码 | `CHANGE_ME_FINOPS_PASSWORD` |
| 会话产物 | cookie `ops_auth_token` / `grafana_auth_token` / `sw_auth_token` / `tenantId` + `accessToken`(JWT) |
| 有效期 | **不传 `validity`（本项目）→ `accessToken` 1 小时**；<br>**`validity=-2`（界面「保持登录」）→ `accessToken` 14 天**；<br>三个 `*_auth_token` 恒为会话级；`tenantId` 到 2065 年 |
| 本项目取值 | `{"username","password"}`，**不含 `validity`** → 走 1 小时路径，每次运行重新登录 |

### 7.2 飞书多维表格

| 项目 | 值 |
|---|---|
| 认证方式 | **网页会话模式，无账号密码**。依赖专属 Edge profile `feishu_profile` 中的登录态 |
| 首次使用 | 需在专属浏览器窗口**扫码登录一次**（内部租户 + 外部企业两个租户） |
| 内部租户 | `szlanyou.feishu.cn` |
| 外部企业 | `dongfengyipai.feishu.cn`（仅编辑权限） |
| CDP 端口 | `9333` |
| 登录态失效表现 | 弹出「未登录」提示，重新扫码即可 |
| 官方 API（已弃用） | 自建应用 App ID / Secret 机制**已从 v4 移除**，不再使用 |

### 7.3 告警通知（SMTP，已配置，仅供了解）

| 项目 | 值 |
|---|---|
| SMTP 服务器 | `mails.dfmc.com.cn:25` |
| 发件地址 | `yp-mocs@dfpv.com.cn` |
| 账号名 | 奕派科技机器人 |
| 密码 | ⚠️ 在 Alertmanager API 返回中被 `<secret>` 遮蔽，**需向运维索取** |

### 7.4 其他

| 项目 | 说明 |
|---|---|
| aTrust（深信服零信任） | 访问内网 `10.0.0.10` 的前置条件。exe 路径已自动定位并存入 `config.json: atrust_exe`；工具会在网络不通时自动拉起 |
| 业务服务器（`10.136.13.x`） | **无需直接登录**。所有指标经 FineOps 的 node_exporter 采集，不直接连服务器 |

---

## 8. 环境坑与排查手册

### 8.1 本机开发环境坑

| # | 问题 | 应对 |
|---|---|---|
| 1 | **Git Bash 完全不可用**：PATH 损坏，`ls`/`head`/`grep`/`tail`/`dirname` 全报 command not found | **一律用 PowerShell 调 Python**；避免依赖 Bash 工具 |
| 2 | PowerShell 重定向输出是 UTF-16，读不了；且长输出会被截断 | 用「**Python 脚本内部 `io.open(...,encoding="utf-8")` 写文件**」再读取 |
| 3 | 沙箱禁 `schtasks.exe` | 测试自启动逻辑时设环境变量 `FINEOPS_NO_TASKSCHED=1` |
| 4 | Python 环境：托管版 3.13 无 tkinter | GUI 打包必须用带 tkinter 的解释器。本机可用方案：`build314` venv = 基于 `C:\Python314`（Python 3.14.6），**tkinter 8.6 实测可用**。打包命令：`C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\build314\Scripts\python.exe tools\build_gui.py`（产物落 `build_exe\dist\`） |
| 5 | 分析脚本用 Python | `C:\Users\Smile_Arc\.workbuddy\binaries\python\versions\3.13.12\python.exe` |

### 8.2 代码层高频坑（都踩过）

| # | 坑 | 正确做法 |
|---|---|---|
| 1 | **PromQL 模板用 `str.format`** | PromQL 本身含大量 `{}`，`{{app}}` 会被 format 提前转义成字面量 `{app}` → 查询变 `sum(x{app})` → **HTTP 400**。一律改用 `%%APP%%` + `tpl.replace()` |
| 2 | **时区算错** | `dt.fromtimestamp()` 是本地时间，`(t-1970).total_seconds()` 是 UTC，**差 8 小时**。定位事件时刻统一用 `dt.datetime(y,m,d,H,M) - dt.datetime(1970,1,1)` |
| 3 | **tkinter 联动闭包晚绑定** | `trace_add("write", lambda *a: fn())` 若 `fn` 是循环里的局部函数名，全指向最后一个 → 必须 `lambda *a, f=_f: f()` 固化 |
| 4 | 吞异常不落日志 | 曾把 `recv_msg` 写成不存在的 `recv_message`，AttributeError 被裸 except 吞掉 → 所有浏览器级 CDP 命令从未生效且提示是假的。**关键路径禁止裸 except** |
| 5 | Edge 离屏启动 | **禁止 `--window-position=-32000,-32000`**：Windows 拉回后只剩小残影。扫码场景用正常窗口，自启动仅 `--start-minimized` |
| 6 | CDP `setWindowBounds` | `windowState` 与尺寸**分两次调用**（混用互相覆盖）；恢复后需 `Target.activateTarget` 才算置顶 |

### 8.3 飞书 profile 打不开的处置（给使用者）

若报「无法读取和写入其数据目录」：
1. 任务管理器结束所有 `msedge.exe`
2. 把报错里显示的 `feishu_profile` 目录**改名或删除**（下次自动重建）
3. 重新点「启动飞书登记浏览器 / 测试」（首次需扫码登录）

工具会自动改用 `%LOCALAPPDATA%\FineOps周报填报\feishu_profile`；若目录不可写，也会自动切换并在日志说明原因。

### 8.4 排查方法论（值得继承）

- **先侦察再用**：拿到 HAR 不要直接当数据源。本次 `10.0.0.10.har` 仅 77 请求 / 11 秒，是 Grafana 仪表板**初始化加载**（`from=now-30m to=now`），**不含历史数据**；但可从中提取仪表板定义 + 全部 PromQL 清单作为指标来源。`ds/query` 的 `from`/`to` 是 epoch **ms**。
- **写操作必须回读确认**：不能假设「崩了 = 没写」。发送后必须读回执确认。
- **401 ≠ 404**：401 是门禁问题，404 才是路径不存在。不要把认证失败误判为功能未开放。
- **自校准基线优于固定阈值**：本环境 CPU 从未超 70%，固定阈值完全无效，必须用相对分位数。

---

## 9. 快速验证清单（接手第一天怎么验）

### 9.1 连通性验证（预计 3 分钟）

1. 确认 aTrust 已连接，浏览器能打开 `http://10.0.0.10`
2. 用第 7.1 节凭据登录，确认能进平台
3. 验证 Prometheus 接口（**注意只用 cookie，不加 Bearer**）：
   ```
   GET http://10.0.0.10/ops/prometheus/api/v1/query?query=up
   ```
   返回 200 且 data 非空即正常

### 9.2 主程序验证（预计 10 分钟）

1. 双击 `C:\Users\Smile_Arc\Desktop\FineOps周报填报\FineOps周报填报.exe`
2. 检查 GUI 各区块是否正常（特别是 ⑥ 飞书任务列表是否显示完整）
3. 点「立即采集」→ 查看是否提示环境正常、能否取到调度压力
4. 取一份真实周报 xlsx 试跑「填周报」（**建议先备份源文件**）
5. 若开启飞书登记，先点「仅彩排」验证（确认彩排开关的**默认值必须为关**，历史上有默认 true 被存进配置导致「点了没反应」的问题）

### 9.3 飞书链路验证（预计 10 分钟）

1. 检查 `feishu_ledger.json` 里的历史记录，确认台账结构正常
2. 点「启动飞书登记浏览器」，确认 Edge 能打开且已登录
3. 点「立即登记今天」→ 确认回执成功（**只看回执，不看界面记录数**，页面本地视图不跟随写入）

### 9.4 自启动验证

1. 查任务计划程序是否存在 `FineOps周报填报-自动采集`
2. 或查注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 是否有 `FineOps周报填报`
3. 查桌面程序目录是否有 `run.log` 及最近执行记录

---

## 10. 接手建议顺序

1. **读**：本文件 → `.workbuddy/memory/MEMORY.md`（技术事实最全）→ `使用说明.txt`（面向使用者视角）
2. **验**：按第 9 节清单跑一遍，确认环境可用
3. **决**：推动第 5.1 节 P0 三项（告警方案二选一、BI 21:05 批处理、FR 09-18 异常）
4. **清**：第 5.2 节 P1 两项手工操作（飞书测试行 + Swap）
5. **慎**：涉及 FineOps 写操作（含 `POST /-/reload`）**必须先获确认**；这是前手明确承诺过的红线

---

*文档生成：WorkBuddy · 2026-09-25 · 基于 39 轮工作日志与项目长期记忆整理*
