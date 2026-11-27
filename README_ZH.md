<div align="center">

<img src="./assets/velo_icon.png" alt="Velo Logo" width="96" height="96" />

# Velo — Windows 代理客户端（内置 Mihomo 内核 · 指定软件全局+TUN · 严格 IP 校验）

**内置 Mihomo 内核的独立 Windows 代理客户端，支持严格出口 IP 校验、指定软件全局+TUN 分流与防泄露 Kill-Switch。**

[English](./README.md) | 简体中文

</div>

---

## 项目简介

**Velo** 是一款轻量级、免安装的 Windows 桌面代理客户端，内置 **Mihomo (Clash.Meta)** 内核与 **Wintun** 虚拟网卡。针对需要确定性路由和真实出口 IP 校验的使用场景，Velo 将 **「严格软件连接（指定软件全局 + TUN）」** 与 **「普通网站连接（系统代理规则分流）」** 清晰分离，并在每次切换节点前后执行严格的出口 IP、国家/地区与 ASN 校验。

## 核心特性

- **双独立连接模式**
  - **严格软件连接（指定软件全局 + TUN）**：仅让指定软件（支持按目录正则、精确 `.exe` 路径或进程名匹配）强制走全局代理 + Wintun TUN 虚拟网卡，其余流量自动走规则分流。
  - **普通网站连接（系统代理）**：仅开启系统代理规则分流，无需 TUN 即可满足日常网页访问。
- **严格出口 IP 校验门禁**
  - 并发测速筛选低延迟候选节点后，先通过独立的 `IP_PROBE` 监听端口探测真实出口 IP、国家/地区与 ASN，校验通过后再热切换主节点，并在切换后再次复核。
  - 未通过地区/IP/ASN 校验的节点会自动加入临时黑名单。
- **防 IP 泄露保护（Kill-Switch）**
  - 在严格软件连接模式下，当本机断网或目标地区全部节点不可用时，可自动关闭指定软件进程，防止网络恢复瞬间泄露真实 IP。
- **智能调度与实时监控**
  - 防抖动节点切换（最小延迟提升阈值 + 冷却时间）、定时健康检查、最快下载节点探测、实时上传/下载速率与本次/月度流量统计。
- **订阅管理与历史回滚**
  - 支持 Clash YAML、Base64、sing-box JSON 及节点链接导入，自动保留历史快照并支持一键回滚。
- **Windows 深度集成**
  - **默认以管理员身份启动**（确保 Wintun TUN 虚拟网卡开箱可用）。
  - **开机自动启动**：基于 Windows 任务计划程序（`HighestAvailable` 最高权限运行，支持电池供电启动）。
  - 系统托盘常驻与 PyWebView 现代化界面。
  - **中英文双语界面（`简体中文 / English`）**：支持顶部快捷切换与设置页持久化保存。

## 技术栈

- **界面**：PyWebView + HTML/CSS/JS
- **后端与内核**：Python 3.11+、Mihomo (`v1.19.34`)、Wintun (`0.14.1`)、Country MMDB
- **核心依赖**：`httpx[socks]`、`PyYAML`、`psutil`、`pystray`、`Pillow`
- **打包工具**：PyInstaller (`--onefile --windowed --uac-admin`)

## 快速开始

### 方式一：直接运行免安装版（推荐）

1. 从 [Releases](../../releases) 下载最新的 `Velo_vX.X.X.exe`。
2. 双击运行（在弹出的 UAC 提示中点击“是”授予管理员权限）。
3. 在 **订阅** 页面导入你的订阅链接或节点内容，回到 **首页** 选择 **严格软件连接** 或 **普通网站连接** 即可使用。

### 方式二：从源码运行

```bash
git clone https://github.com/DustScarbJ/Velo.git
cd Velo

# 创建虚拟环境并安装依赖
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 下载 Mihomo 内核、wintun.dll 与 Country.mmdb 到 core/ 目录
python scripts/download_core.py

# 启动 Velo（默认将请求管理员权限）
python run.py
```

## 打包独立 EXE

```bash
python scripts/download_core.py
python scripts/build_exe.py
```

打包完成后将在 `dist/Velo_v0.1.2.exe` 生成单文件免安装可执行程序。

## 运行测试

```bash
pytest -q
```

## 免责声明

本项目仅用于合法的网络调试、隐私保护及授权访问场景，请遵守所在地法律法规。

## 开源协议

[MIT License](./LICENSE)
