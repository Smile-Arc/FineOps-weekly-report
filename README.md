# FineOps 周报填报

FineOps 运维周报「负载情况」自动填报工具。从 FineOps 平台（Prometheus / SkyWalking / decision-ops 三套接口）取数，自动写入周报 xlsx 的「负载情况」工作表，并按阈值判定是否预警/扩容。

- 主程序：单文件 GUI（`tkinter`），仅依赖标准库 + `openpyxl`，不依赖 `requests`
- 打包：PyInstaller 单文件 exe，免装 Python
- 运行模式：图形界面 / `--autostart` 静默采集 / 命令行模式

## 目录结构

```
weekly_load_report.py        主程序（GUI + 取数 + 写表 + 飞书填报）
build/
  FineOps周报填报.spec        PyInstaller 打包配置
  使用说明.txt                面向使用者的操作手册
FineOps项目交接文档.md        接口/鉴权/指标口径/踩坑的完整交接说明
thresholds.json              预警与扩容阈值
tools/                       开发期接口探测与调试脚本（非运行必需）
```

## 数据来源

| 来源 | 典型路径 | 用途 |
|---|---|---|
| FineOps 内置 Prometheus | `/ops/prometheus/api/v1/query` | 服务器与应用各项指标 |
| SkyWalking OAP 聚合 | `/skywalking_oap/query/metrics/...` | 并发用户峰值 |
| FineOps 原生接口 | `/ops/decision/ops/...` | 调度压力 |

鉴权要点：`/ops/decision/**` 需要 Bearer token + cookie 双份；Prometheus / Alertmanager / Grafana / SkyWalking 仅需 cookie，多带 Bearer 反而 401。

## 快速开始

```bash
pip install openpyxl
set FINOPS_HOST=http://your-fineops-host
set FINOPS_USERNAME=admin
set FINOPS_PASSWORD=your-password
python weekly_load_report.py
```

打包：

```bash
pyinstaller build/FineOps周报填报.spec
```

## 配置

首次运行会在同目录生成 `config.json`。密码等敏感项支持用环境变量注入，优先级高于代码内默认值：

| 环境变量 | 含义 |
|---|---|
| `FINOPS_HOST` | FineOps 地址 |
| `FINOPS_USERNAME` | 登录账号 |
| `FINOPS_PASSWORD` | 登录密码 |

`config.json`、飞书浏览器登录态目录 `feishu_profile/`、采集产物 `output/` 均已在 `.gitignore` 中排除，不会进入版本库。

## 关于本仓库的脱敏

本仓库为源码备份，**所有明文凭据已移除**：

- 登录密码 → `CHANGE_ME_FINOPS_PASSWORD` / 环境变量 `FINOPS_PASSWORD`
- 飞书多维表格 token → `YOUR_FEISHU_BASE_TOKEN`
- 内网主机地址 → 示例地址 `10.0.0.10`

`tools/` 下为开发期一次性探测脚本，部分脚本（如 `debug_window.py`、`_taskeditor_cls.py`）本身就是代码片段，无法独立运行，属历史遗留，仅供参考。

## 许可

内部工具，未附开源许可。
