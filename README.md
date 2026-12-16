# FineOps 周报助手 2.0.0

面向 Windows 的 FineOps 运维周报工具。从 Prometheus、SkyWalking 和 decision-ops 采集服务器与应用指标，先展示数值、来源、缺失原因及预警/扩容依据，经确认后生成 Excel；飞书巡检登记也先预览目标和内容，再确认提交。

采用与 aTrust 登录助手一致的 CustomTkinter 视觉组件，支持图形界面、APScheduler 后台精确定时与 Cron、静默统计和命令行运行，并保留旧 `--autostart` 入口。Windows 发布包免装 Python。

## 主分支新增功能（尚未发布）

在「结果与生成 → 即时查询」里选最近一段时间或输入北京时间起止点，点击「立即查询」即可查看 BI、FR 的 50 项指标。无需模板。勾选「仅需核对」可集中查看缺口、无数据和请求失败的项目。即时查询只读取在线指标，保留已有周报预览，不写 Excel 或峰值历史。

统计区间支持 15 秒至 7 天。查询步长控制 Prometheus 计算点间距，CPU 平均窗口只影响 CPU。并发和调度压力受各自接口限制。详见[即时查询操作说明](docs/用户操作说明.md#即时查询)。已发布的 v2.0.0 安装包和 ZIP 不含此功能。

## 下载与安装

从 [v2.0.0 正式版](https://github.com/Smile-Arc/FineOps-weekly-report/releases/tag/v2.0.0) 的 Assets 下载 Windows x64 安装包或免安装 ZIP。需要仓库访问权限。下载同名 `.sha256`，在 PowerShell 中运行 `Get-FileHash .\FineOps-2.0.0-Setup-x64.exe -Algorithm SHA256` 比对摘要。校验 ZIP 时替换文件名。GitHub 自动生成的 Source code 压缩包仅供源码开发。

运行 `FineOps-2.0.0-Setup-x64.exe` 安装。安装向导与主程序共用 FineOps 图表标识、固定侧栏、浅色卡片和青绿色主操作。双击后按中文向导选择目录、开始菜单与桌面快捷方式；默认仅供当前用户安装，无需管理员权限。安装后从开始菜单启动，也可通过 Windows「已安装的应用」卸载。免安装版请完整解压 `FineOps-2.0.0.zip` 后运行。

| 文件 | 用途 |
|---|---|
| `FineOps周报助手.exe` | 双击打开图形界面 |
| `FineOpsCLI.exe` | 在 PowerShell/命令提示符中运行，保留终端输出和交互确认 |
| `使用说明.md` | 普通用户操作说明，源码版本见 [用户操作说明](docs/用户操作说明.md) |

新版使用固定侧栏、卡片表单与青绿色主操作。结果页支持指标统计、筛选和搜索；连接检查、错误/成功提示、生成/写入确认、日期、阈值、飞书预览与任务编辑统一为应用主题。长内容可滚动并复制脱敏文字，确认默认取消；文件选择保留 Windows 系统对话框。完整范围见 [界面审查记录](docs/ui-audit.md)。

首次在「连接与设置」填写 FineOps 地址、账号、密码，点击「检查三类接口连接」。密码默认仅用于本次会话；需要跨次保存时勾选 Windows DPAPI 加密保存。已有用户请通过「导入旧配置」迁移，详见下文。

实际 GUI、exe、安装/同版本覆盖/卸载、DPI 和端到端运行结果，以及真实环境验证限制，统一见 [测试与验收](docs/测试与验收.md)。安装包旁的 `.exe.sha256` 可用于校验下载完整性。

## 桌面工作空间

周报采集页采用通栏单列布局，模板、日期范围、输出和阈值按操作顺序排列，日期范围及两个选择按钮保持在同一行。首页「峰值统计」提供「立即统计」「定时设置」，并展示本机按日保存的调度压力与并发峰值历史及采样覆盖，最近日期在前，可在表格中独立滚动；检查与采集操作固定在页面底部。窗口较小时页面内容可滚动，底部操作仍可见。结果表各列宽度尽量均衡；空间不足时可横向滚动。验证尺寸及应用缩放范围见测试与验收。

| 页面 | 常用操作 |
|---|---|
| **1 周报采集** | 选择 `.xlsx` 模板、统计期、输出文件，检查配置与模板，采集并预览；也可立即统计、设置周期任务并查看采样覆盖 |
| **2 结果与生成** | 筛选与搜索指标，选中后点「查看指标详情」或双击行查看来源、查询、单元格和生效阈值，确认后生成 Excel，定位文件 |
| **3 飞书填报** | 管理表格任务，纯本地预览目标和全部字段，确认登记；按台账预览并撤销今天已登记项 |
| **4 连接与设置** | 连接检查、承载上限、CPU 窗口、GC 分位数、aTrust、旧配置导入、用户数据目录 |
| **运行记录** | 查找错误、导出脱敏日志，查看任务进度与失败原因 |

任务在后台线程执行，同一窗口重复点击和不同进程的同时执行均受保护。底部提供取消和失败重试；关闭正在工作的窗口会先请求取消，待当前请求结束后关闭。已确认完成的文件或飞书写入不会因取消而回滚。

## 配置与迁移

用户配置和运行态默认存于 `%LOCALAPPDATA%\FineOpsWeeklyReport`，程序目录用于发布文件。可在「连接与设置 → 打开用户数据目录」定位。

| 配置 | 含义 |
|---|---|
| `FINOPS_HOST` / `FINOPS_USERNAME` / `FINOPS_PASSWORD` | 环境变量覆盖文件中的对应配置；由环境变量提供的值不会被新配置另行保存 |
| `FINEOPS_DATA_DIR` | 指定独立用户数据目录，适合测试或隔离运行 |
| `config.json` | 连接、阈值相关参数、飞书任务和历史输入；密码默认不保存，勾选后以本机 Windows 用户的 DPAPI 密文保存 |
| `pressure_store.json` / `user_count_store.json` | 调度压力和并发用户日累计 |
| `feishu_ledger.json` | 飞书逐条登记台账，含原目标和写入结果 |
| `thresholds.json` | 上次生效阈值快照；默认使用当前 Excel 模板的文字规则 |
| `run.log` / `run.log.1` | 统一脱敏日志，滚动保留约 2 MB 和上一份 |
| `feishu_profile/` | 专属浏览器登录态，应保留在用户本机 |

升级时，选择「连接与设置 → 导入旧配置」，手动选取旧安装目录中的 `config.json`。原文件不变；相邻的日累计、飞书台账和阈值文件只在新数据目录尚无同名文件时迁移。浏览器 profile 不随配置导入，需在专属浏览器中手动重新登录。DPAPI 密文不能作为跨 Windows 账号或跨电脑通用的密码备份。

请勿将真实配置、日志、浏览器登录态、日累计、飞书台账或报告作为源码或安装包内容提交。仓库 `.gitignore` 排除了常见运行态和构建产物，发布构建按资源白名单收集。

## 数据来源与业务口径

| 来源 | 路径 | 鉴权与用途 |
|---|---|---|
| Prometheus | `/ops/prometheus/api/v1/query` | 仅 cookie；服务器 CPU、内存、磁盘、Inode 和应用比例/GC |
| SkyWalking | `/skywalking_oap/query/metrics/service`、`.../history/service` | 仅 cookie；并发用户峰值，实时约 7 天留存，历史月度接口 3 小时粒度 |
| decision-ops | `/ops/decision/ops/...` | Bearer + cookie；项目和最近 24 小时调度压力，压力请求携带项目选择 cookie |

登录继续使用 `POST /ops/decision/login`，不增加保持登录或长期凭据落盘；会话失效清理旧凭据后重登一次。只读接口采用有界超时与有限重试，错误日志标明接口。三类接口的鉴权差异保持原样。

- 统计期统一为北京时间 UTC+08:00，开始日 00:00:00 至结束日 23:59:59；跨年日期按请求区间处理。
- CPU 仍为 idle rate 反算，默认 5 分钟窗口；区间峰值/均值采用既有 5 分钟子查询采样。应用比例和重复序列的聚合保持原有最大值口径。
- 服务器使用率为百分数，应用比例为 0–1；调度压力除以 100，并发用户峰值除以 BI/FR 配置承载上限；GC 为各实例 2 分钟 GC 累计时长的配置分位数再取最大，默认 P99、2 分钟步长。
- 峰值统计保存源端实际采样时间点，按北京时间零点分日、同一时间点去重；多日合并先按报告区间裁剪再取峰值。历史详情分别显示各来源的首末采样、峰值时刻和缺口；旧式仅有最大值的记录保留并标注范围未核实，不据采集时刻推断精确范围。历史调度缺少同口径数据默认留空，覆盖不足明确标注。
- **零是有效数据**；无采样和请求失败不替换为零。`partial` 表示有可用值但来源失败或覆盖不完整，应结合原因评估；预览和 Excel 摘要避免把缺失当作正常。
- 阈值来自服务器表头和应用备注，保留严格 **`>`** 及原 AND/OR 含义；等于阈值不触发。默认当前模板生效，勾选沿用后采用上次快照。

「周报采集 → 查看/编辑阈值…」可编辑服务器规则及 BI/FR 备注并保存本机快照，自动选择沿用；下次重新预览生效，不直接改模板。日期支持日历选择、「最近 7 天」和「上个完整周」。

Excel 写入按标签和目标单元格定位，检查重复标签、目标公式和模板变化；修改值与相应预警标记，保留其它工作表、样式和公式。目标已存在时先备份，保存使用临时文件与原子替换；占用、备份或序列化失败会明确报错。模板中 openpyxl 不支持的复杂部件限制见验收记录。

## 峰值定时统计与飞书登记

自动统计需要用户环境变量 `FINOPS_PASSWORD`，或勾选本机加密保存密码，然后在首页「峰值统计 → 定时设置」保存并应用。支持精确单次日期时间、固定秒间隔，以及 5/6/7 段标准 Cron。Cron 页面提供每小时、每天和工作日快捷模板、按秒/分/时/日/月/周/年字段编辑和直接修改表达式，实时显示未来五次北京时间触发时间；连接与设置分为平台连接、采集参数和网络与本机三个分区。传统 Cron 的星期日为 0，日与星期同时限定时沿用 Cron 的“任一匹配”规则。扩展 `L/W/#` 字段暂不支持。旧分钟间隔配置会自动换算为等效秒数。

保存后注册 Windows 当前用户登录启动项并立即启动隐藏后台进程。APScheduler 与 croniter 使用 MIT 许可，调度任务及下次运行状态保存在用户目录 `scheduler.sqlite`；Croniter 解析校验，APScheduler 执行一次性、间隔或日历触发。主界面退出不停止服务，后台 SQLite 任务在进程重启后恢复；进程互斥、最多一个采集实例、默认错过 24 小时内补跑和 3 次/5 分钟失败重试。电脑需开机并登录，后台依赖当前用户 Windows 会话，不是系统服务，未登录时不会采集。所有任务时间使用北京时间 UTC+08:00。

统计只检查 FineOps 网络并保存调度压力和并发用户峰值，不生成周报或自动向飞书写入。调度压力源仅保留最近 24 小时，关机、未登录、断网或源端无数据时不能保证补回；秒级 Cron 是触发精度输入，实际启动仍受 Windows 与网络调度影响，不构成实时保证。「按粒度覆盖」不代表连续监测。旧 `--autostart` 入口仅保留兼容用途。

飞书预览完全在本地解析任务与已有指标，不启动浏览器或写表；需要实时来源的值尚不可用时，先在首页「峰值统计」执行「立即统计」。确认后才访问目标表格并提交，首次需在专属 Edge 浏览器手动扫码。每条登记先写本地台账，再核对服务端本轮回执；同日已登记项不重发。回执不明的项标为待核对并阻止自动重发，也不自动删除；请按台账中的原目标和 recordId 手工核对。撤销仅针对工具确认写成的记录，执行前仍展示目标并确认。

## 源码运行、演示与 CLI

使用带 tkinter 的 Python 3.14（本交付构建环境）创建隔离环境。运行依赖由 `requirements.txt` 固定，包含 APScheduler、croniter、SQLAlchemy SQLite 持久调度：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe weekly_load_report.py
```

无需真实平台即可查看界面和合成结果：

```powershell
.\release\FineOps-2.0.0\FineOps周报助手.exe --demo
.\.venv\Scripts\python.exe weekly_load_report.py --demo
```

演示窗口明确标示「演示数据」，使用合成模板与指标，阻止真实平台采集、飞书提交和自启动注册。演示设置和阈值仅本次有效，不导入正式配置。演示日志、合成模板和默认输出存放在数据目录的 `demo` 子目录，生成的 Excel 仅供检查流程。

CLI 推荐先彩排，再核对终端目标与结果后执行：

```powershell
$env:FINOPS_HOST = 'https://your-fineops-host'
$env:FINOPS_USERNAME = 'your-account'
.\release\FineOps-2.0.0\FineOpsCLI.exe --src 'C:\Reports\template.xlsx' --out 'C:\Reports\weekly.xlsx' --start 2026-12-01 --end 2026-12-07 --thresholds file --no-gui --dry-run
.\release\FineOps-2.0.0\FineOpsCLI.exe --src 'C:\Reports\template.xlsx' --out 'C:\Reports\weekly.xlsx' --start 2026-12-01 --end 2026-12-07 --thresholds file --no-gui
```

第二条会展示预览并要求输入 `YES`；无人值守时必须在核对彩排后显式增加 `--yes`，此参数仅授权本次 Excel 生成。`--thresholds file/saved/ask` 分别使用模板/保存快照/询问；省略日期时按符合规则的模板文件名识别。CLI 不自动填报飞书。

## 测试与构建

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\build\build.ps1
```

`build/build.ps1` 安装固定构建依赖、先运行测试、再调用可迁移的 `build/FineOps周报填报.spec`，生成 `dist/FineOps周报助手.exe` 和 `dist/FineOpsCLI.exe`。关键审查记录：[采集与网络](docs/collection-audit.md)、[Excel](docs/excel-audit.md)、[飞书](docs/feishu-audit.md)、[配置与运行态](docs/runtime-audit.md)。历史业务与接口背景保留在 [项目交接文档](FineOps项目交接文档.md)，日常操作以 2.0.0 用户说明为准。

构建时，完整回归日志会写入 `test-results/unittest.log`。最终 exe 完成模拟接口和桌面验收后，在 Git 工作区运行 `tools/package_release.py`。脚本核对程序哈希、归档内容、测试用例清单和文件时间，拒绝使用早于当前源码的测试日志或程序。构建清单记录当前 Git 提交与实际输入文件的 SHA-256。脚本只整理本地交付目录、ZIP 和校验文件，不上传或发布。

安装向导使用 Inno Setup，安装编译器后运行 `build/build-installer.ps1 -CompilerPath 'C:\path\to\ISCC.exe'`。脚本先验证交付文件哈希，再从白名单编译 Setup.exe 并生成 `.sha256` 文件。安装器不捆绑配置、登录态或报告，不启用定时统计；卸载保留用户数据和自行生成的文件。启用过定时统计时，请先在首页「峰值统计 → 定时设置」停用，再卸载。

内部工具，仓库未附开源许可。
