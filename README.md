<div align="center">

<img src="./assets/velo_icon.png" alt="Velo Logo" width="96" height="96" />

# Velo — Windows Mihomo Proxy Client | Windows 代理客户端

**A standalone Windows proxy client with built-in Mihomo kernel, strict exit-IP verification, per-app Global+TUN routing, and anti-leak Kill-Switch.**

**Windows 代理客户端：内置 Mihomo 内核、指定软件全局+TUN、严格出口 IP 校验与防泄露 Kill-Switch。**

English | [简体中文](./README_ZH.md)

</div>

---

## Overview

**Velo** is a lightweight, standalone Windows desktop proxy client powered by an embedded **Mihomo (Clash.Meta)** kernel and **Wintun** virtual network adapter. Designed for users who need deterministic routing and verified exit IPs, Velo separates **Strict Per-App Global + TUN** mode from **Ordinary Web Rule Proxy** mode, and verifies every node's real exit IP before and after switching.

## Key Features

- **Dual Independent Connection Modes**
  - **Strict App Mode (`Strict Per-App Global + TUN`)**: Routes selected applications (by directory regex, exact `.exe` path, or process name) through a global proxy + Wintun TUN interface, while all other traffic follows standard rules.
  - **Web Rule Mode (`System Proxy`)**: Lightweight rule-based system proxy for browsers without requiring TUN.
- **Strict Exit-IP Verification Gate**
  - Tests candidate nodes concurrently for latency, then probes the actual exit IP, country/region, and ASN via an isolated `IP_PROBE` listener before hot-switching the active proxy group, followed by post-switch confirmation.
  - Automatically blacklists nodes that fail IP/region/ASN checks.
- **Anti-Leak Kill-Switch**
  - In Strict App Mode, if local internet drops or all nodes in the target region fail, Velo can automatically terminate designated apps to prevent real-IP leakage.
- **Smart Scheduler & Live Telemetry**
  - Anti-flapping node switching (minimum improvement threshold + cooldown), periodic health monitoring, fastest download speed probing, real-time upload/download speed, and session/monthly traffic statistics.
- **Subscription Management & Rollback**
  - Supports Clash YAML, Base64, sing-box JSON, and raw proxy links, with automatic history snapshots and one-click rollback.
- **Windows Integration**
  - Runs with **Administrator privileges by default** (required for Wintun TUN).
  - **Auto-Start on Boot** via Windows Task Scheduler (`HighestAvailable` run level, battery-safe).
  - System tray integration (`pystray`) and clean PyWebView UI.
  - **Bilingual UI (`English / 简体中文`)** with instant language switcher in the top bar and Settings.

## Tech Stack

- **UI**: PyWebView + HTML/CSS/JS
- **Backend & Core**: Python 3.11+, Mihomo (`v1.19.34`), Wintun (`0.14.1`), Country MMDB
- **Libraries**: `httpx[socks]`, `PyYAML`, `psutil`, `pystray`, `Pillow`
- **Packaging**: PyInstaller (`--onefile --windowed --uac-admin`)

## Quick Start

### Option 1: Portable Release (Recommended)

1. Download the latest `Velo_vX.X.X.exe` from [Releases](../../releases).
2. Double-click to run (accept the UAC Administrator prompt).
3. Go to the **Subscription** tab to import your subscription link or node list, then toggle **Strict App Mode** or **Web Rule Mode** on the Home tab.

### Option 2: Run from Source

```bash
git clone https://github.com/DustScarbJ/Velo.git
cd Velo

# Create virtual environment and install dependencies
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Download Mihomo kernel, wintun.dll, and Country.mmdb into core/
python scripts/download_core.py

# Run Velo (will prompt for Administrator privileges)
python run.py
```

## Build Portable Executable

```bash
python scripts/download_core.py
python scripts/build_exe.py
```

The standalone executable will be generated at `dist/Velo_v0.1.2.exe`.

## Testing

```bash
pytest -q
```

## Disclaimer

This project is intended for legitimate network debugging, privacy protection, and authorized access scenarios only. Users are responsible for complying with local laws and regulations.

## License

[MIT License](./LICENSE)
