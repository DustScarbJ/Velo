let api = null;
let state = { status: {}, config: {}, subscriptions: [], switches: [], logs: [] };
let runningAppsCache = [];
let currentLang = "zh-CN";

const I18N = {
  "zh-CN": {
    "top.admin": "管理员",
    "top.adminTitle": "已获取管理员权限，支持 TUN 模式",
    "tab.home": "首页",
    "tab.sub": "订阅",
    "tab.logs": "记录",
    "tab.settings": "设置",
    "err.relaunchAdmin": "以管理员重启",
    "err.connectFail": "连接失败",
    "err.speedFail": "测速失败",
    "err.pasteSub": "请粘贴订阅链接或节点内容",
    "err.importFail": "导入失败",
    "err.updateFail": "更新失败",
    "err.rollbackFail": "回滚失败",
    "err.autostartFail": "设置开机自启失败",
    "status.disconnected": "未连接",
    "status.connecting": "正在连接并严格校验...",
    "status.connectedStrict": "已连接（严格软件全局 + TUN）",
    "status.connectedWeb": "已连接（普通网站规则代理）",
    "status.recovering": "节点异常，自动切换中...",
    "status.error": "连接未通过校验",
    "status.subDefault": "导入订阅后选择下方任意一种连接方式",
    "conn.strictTitle": "严格软件连接",
    "conn.strictDesc": "指定软件全局 + TUN · 防 IP 泄露",
    "conn.webTitle": "普通网站连接",
    "conn.webDesc": "规则代理 · 仅系统代理，无需 TUN",
    "geo.fetching": "正在获取位置...",
    "geo.verified": "✓ IP 已严格校验",
    "geo.unknown": "未知",
    "apps.title": "软件 IP 检测状态",
    "apps.desc": "仅当出口 IP 与 TUN 全局均满足要求时显示绿色钩子",
    "apps.manage": "管理",
    "apps.empty": "尚未指定软件，点击右上角“管理”添加",
    "apps.statusPrefix": "状态：",
    "region.title": "目标地区",
    "region.retest": "重新测速",
    "region.JP": "日本",
    "region.HK": "香港",
    "region.SG": "新加坡",
    "region.US": "美国",
    "region.TW": "台湾",
    "region.ALL": "自动",
    "mode.title": "代理模式",
    "mode.rule": "规则",
    "mode.global": "全局",
    "mode.direct": "直连",
    "mode.sysproxy": "系统代理",
    "mode.tun": "TUN 模式",
    "tel.up": "↑ 实时上传",
    "tel.down": "↓ 实时下载",
    "tel.session": "本次流量",
    "tel.monthly": "本月累计",
    "tel.currentNode": "当前连接节点",
    "tel.fastestNode": "最快下载节点",
    "tel.testing": "(测速中...)",
    "tel.waitTest": "等待首次测速...",
    "sub.importTitle": "导入订阅",
    "sub.importDesc": "支持 Clash 订阅链接、Base64、sing-box JSON 或直接粘贴节点链接",
    "sub.namePh": "订阅名称（可选，如：主力机场）",
    "sub.sourcePh": "粘贴订阅链接 (https://...) 或节点内容",
    "sub.importBtn": "导入并应用",
    "sub.activeTitle": "当前订阅",
    "sub.none": "暂无订阅，请在上方粘贴链接导入。",
    "sub.updateBtn": "更新订阅",
    "sub.rollbackBtn": "回滚上一版",
    "sub.infoName": "名称：",
    "sub.infoCount": "节点数：",
    "sub.infoUnit": " 个",
    "sub.infoFmt": "格式：",
    "sub.infoTime": "更新时间：",
    "logs.statusTitle": "运行状态",
    "logs.refresh": "刷新",
    "logs.switchTitle": "节点切换记录",
    "logs.rawTitle": "运行日志（点击展开）",
    "logs.kvNode": "当前节点",
    "logs.kvIp": "出口 IP / 地区",
    "logs.kvKernel": "内核状态",
    "logs.kvRunning": "运行中",
    "logs.kvStopped": "未运行",
    "logs.kvBlacklist": "黑名单 / 冷却",
    "logs.kvBlacklisted": "个拉黑",
    "logs.kvCooldown": "冷却",
    "logs.noSwitches": "暂无切换记录",
    "set.perAppTitle": "指定软件全局 + TUN",
    "set.perAppDesc": "选中的软件走全局代理 + TUN，其余软件自动走规则分流",
    "set.selectApp": "+ 选择软件",
    "set.chipsEmpty": "尚未添加指定软件，点击下方“选择软件”添加",
    "set.dirSuffix": " (目录)",
    "set.chipTip": "\n点击切换启用状态",
    "set.advTitle": "高级参数",
    "set.language": "界面语言 / Language",
    "set.autostart": "开机自动启动（管理员权限）",
    "set.autoSysproxy": "开启 TUN 时自动关闭系统代理",
    "set.killswitch": "断网或节点全失效时自动关闭指定软件（防 IP 泄露）",
    "set.strictIp": "严格 IP 校验模式（不符即切换）",
    "set.timeout": "测速超时 (ms)",
    "set.concurrency": "并发数 (4-8)",
    "set.improveMs": "最小提升 (ms)",
    "set.cooldown": "切换冷却 (秒)",
    "set.incRegex": "自定义地区正则（留空使用预设）",
    "set.incRegexPh": "例如: 日本|JP|Tokyo",
    "set.excRegex": "排除关键词正则",
    "set.saveBtn": "保存设置",
    "modal.title": "选择需要全局代理的软件",
    "modal.close": "关闭",
    "modal.searchPh": "搜索正在运行的软件...",
    "modal.browse": "浏览 .exe",
    "modal.matchDir": "匹配所在目录（推荐，含子进程）",
    "modal.matchExe": "仅精确路径",
    "modal.empty": "未找到匹配软件，可点击右上角“浏览 .exe”手动选择",
  },
  en: {
    "top.admin": "Admin",
    "top.adminTitle": "Running as Administrator (TUN supported)",
    "tab.home": "Home",
    "tab.sub": "Subs",
    "tab.logs": "Logs",
    "tab.settings": "Settings",
    "err.relaunchAdmin": "Restart as Admin",
    "err.connectFail": "Connection failed",
    "err.speedFail": "Speed test failed",
    "err.pasteSub": "Please paste a subscription URL or node links",
    "err.importFail": "Import failed",
    "err.updateFail": "Update failed",
    "err.rollbackFail": "Rollback failed",
    "err.autostartFail": "Failed to update auto-start",
    "status.disconnected": "Disconnected",
    "status.connecting": "Connecting & verifying IP...",
    "status.connectedStrict": "Connected (Strict App Global + TUN)",
    "status.connectedWeb": "Connected (Web Rule Proxy)",
    "status.recovering": "Node unhealthy, switching...",
    "status.error": "Verification failed",
    "status.subDefault": "Import a subscription and choose a connection mode below",
    "conn.strictTitle": "Strict App Mode",
    "conn.strictDesc": "Per-app Global + TUN · Anti-leak",
    "conn.webTitle": "Web Rule Mode",
    "conn.webDesc": "Rule proxy · System proxy, no TUN",
    "geo.fetching": "Fetching location...",
    "geo.verified": "✓ Exit IP Verified",
    "geo.unknown": "Unknown",
    "apps.title": "App IP Readiness",
    "apps.desc": "Green check only when both exit IP and TUN global routing pass",
    "apps.manage": "Manage",
    "apps.empty": "No apps configured yet. Click \"Manage\" to add.",
    "apps.statusPrefix": "Status: ",
    "region.title": "Target Region",
    "region.retest": "Retest",
    "region.JP": "Japan",
    "region.HK": "Hong Kong",
    "region.SG": "Singapore",
    "region.US": "USA",
    "region.TW": "Taiwan",
    "region.ALL": "Auto",
    "mode.title": "Proxy Mode",
    "mode.rule": "Rule",
    "mode.global": "Global",
    "mode.direct": "Direct",
    "mode.sysproxy": "System Proxy",
    "mode.tun": "TUN Mode",
    "tel.up": "↑ Upload",
    "tel.down": "↓ Download",
    "tel.session": "Session",
    "tel.monthly": "Monthly",
    "tel.currentNode": "Current Node",
    "tel.fastestNode": "Fastest Node",
    "tel.testing": "(Testing...)",
    "tel.waitTest": "Waiting for probe...",
    "sub.importTitle": "Import Subscription",
    "sub.importDesc": "Supports Clash YAML URLs, Base64, sing-box JSON, or raw proxy links",
    "sub.namePh": "Subscription name (optional)",
    "sub.sourcePh": "Paste subscription URL (https://...) or node links",
    "sub.importBtn": "Import & Apply",
    "sub.activeTitle": "Active Subscription",
    "sub.none": "No subscription yet. Paste a URL above to import.",
    "sub.updateBtn": "Update",
    "sub.rollbackBtn": "Rollback",
    "sub.infoName": "Name: ",
    "sub.infoCount": "Nodes: ",
    "sub.infoUnit": "",
    "sub.infoFmt": "Format: ",
    "sub.infoTime": "Updated: ",
    "logs.statusTitle": "Runtime Status",
    "logs.refresh": "Refresh",
    "logs.switchTitle": "Node Switch History",
    "logs.rawTitle": "Runtime Logs (click to expand)",
    "logs.kvNode": "Current Node",
    "logs.kvIp": "Exit IP / Region",
    "logs.kvKernel": "Kernel",
    "logs.kvRunning": "Running",
    "logs.kvStopped": "Stopped",
    "logs.kvBlacklist": "Blacklist / Cooldown",
    "logs.kvBlacklisted": "blacklisted",
    "logs.kvCooldown": "cooldown",
    "logs.noSwitches": "No switch history yet",
    "set.perAppTitle": "Per-App Global + TUN",
    "set.perAppDesc": "Selected apps use Global + TUN; all other traffic uses Rule routing",
    "set.selectApp": "+ Add App",
    "set.chipsEmpty": "No apps added yet. Click \"+ Add App\" below.",
    "set.dirSuffix": " (Dir)",
    "set.chipTip": "\nClick to toggle enabled",
    "set.advTitle": "Advanced Settings",
    "set.language": "Language / 界面语言",
    "set.autostart": "Launch at Windows startup (Admin)",
    "set.autoSysproxy": "Disable System Proxy when TUN is enabled",
    "set.killswitch": "Kill-Switch: close target apps on network/node failure",
    "set.strictIp": "Strict IP verification (switch on mismatch)",
    "set.timeout": "Speedtest Timeout (ms)",
    "set.concurrency": "Concurrency (4-8)",
    "set.improveMs": "Min Improvement (ms)",
    "set.cooldown": "Cooldown (sec)",
    "set.incRegex": "Custom Region Regex (blank for preset)",
    "set.incRegexPh": "e.g. Japan|JP|Tokyo",
    "set.excRegex": "Exclude Keyword Regex",
    "set.saveBtn": "Save Settings",
    "modal.title": "Select App for Global Proxy",
    "modal.close": "Close",
    "modal.searchPh": "Search running apps...",
    "modal.browse": "Browse .exe",
    "modal.matchDir": "Match directory (recommended, includes child processes)",
    "modal.matchExe": "Exact .exe path only",
    "modal.empty": "No matching apps found. Click \"Browse .exe\" to pick manually.",
  },
};

const COUNTRY_NAMES = {
  "zh-CN": { JP: "日本", HK: "香港", SG: "新加坡", US: "美国", TW: "台湾", KR: "韩国", GB: "英国", DE: "德国" },
  en: { JP: "Japan", HK: "Hong Kong", SG: "Singapore", US: "USA", TW: "Taiwan", KR: "South Korea", GB: "UK", DE: "Germany" },
};

function t(key) {
  const dict = I18N[currentLang] || I18N["zh-CN"];
  return dict[key] ?? I18N["zh-CN"][key] ?? key;
}

function applyI18n(lang) {
  currentLang = lang === "en" ? "en" : "zh-CN";
  document.documentElement.lang = currentLang;

  document.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  });
  document.querySelectorAll("[data-i18n-title]").forEach((node) => {
    node.title = t(node.dataset.i18nTitle);
  });

  const btnLang = el("btn-lang-toggle");
  if (btnLang) btnLang.textContent = currentLang === "en" ? "中文" : "EN";
  const selLang = el("cfg-language");
  if (selLang) selLang.value = currentLang;
}

function el(id) { return document.getElementById(id); }

function formatBps(bps) {
  const n = Number(bps || 0);
  if (n < 1024) return `${n} B/s`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB/s`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB/s`;
}

function formatBytes(b) {
  const n = Number(b || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function showError(msg, needAdmin = false) {
  const banner = el("error-banner");
  if (!msg) {
    banner.classList.add("hidden");
    return;
  }
  el("error-text").textContent = msg;
  el("btn-uac-relaunch").classList.toggle("hidden", !needAdmin);
  banner.classList.remove("hidden");
}

function switchTab(tabName) {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x.dataset.tab === tabName));
  document.querySelectorAll(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + tabName));
  if (tabName === "logs") refreshRecords();
}

function renderAll() {
  const st = state.status || {};
  const cfg = state.config || {};
  applyI18n(cfg.language || currentLang);

  // Top bar
  const dot = el("brand-dot");
  dot.className = "brand-dot " + (st.state || "");
  const adminPill = el("admin-pill");
  adminPill.textContent = st.is_admin ? t("top.admin") : "";
  adminPill.classList.toggle("show", !!st.is_admin);

  // Banners
  const conflict = el("conflict-banner");
  if (st.conflict_warning) {
    conflict.textContent = st.conflict_warning;
    conflict.classList.remove("hidden");
  } else {
    conflict.classList.add("hidden");
  }
  const ksBanner = el("killswitch-banner");
  if (st.kill_switch_alert) {
    ksBanner.textContent = st.kill_switch_alert;
    ksBanner.classList.remove("hidden");
  } else {
    ksBanner.classList.add("hidden");
  }
  if (st.error_message) {
    showError(st.error_message, false);
  }

  // Hero card & Dual Connection Switches
  const isConn = st.state === "connected";
  const isBusy = st.state === "connecting" || st.state === "recovering";
  const prof = st.connection_profile || "";
  const swStrict = el("switch-strict-app");
  const swWeb = el("switch-web-rule");
  swStrict.disabled = isBusy;
  swWeb.disabled = isBusy;
  swStrict.checked = isConn && prof === "strict_app";
  swWeb.checked = isConn && prof === "web_rule";
  el("box-strict-app").classList.toggle("active", swStrict.checked);
  el("box-web-rule").classList.toggle("active", swWeb.checked);

  const titleMap = {
    disconnected: t("status.disconnected"),
    connecting: t("status.connecting"),
    connected: prof === "strict_app" ? t("status.connectedStrict") : t("status.connectedWeb"),
    recovering: t("status.recovering"),
    error: t("status.error"),
  };
  el("status-title").textContent = titleMap[st.state] || t("status.disconnected");
  el("status-sub").textContent = (st.state === "disconnected" && !st.step_message) || st.step_message === "未连接"
    ? t("status.subDefault")
    : (st.step_message || t("status.subDefault"));

  // Google-style GeoIP location bar
  const geoBar = el("geo-bar");
  const vbar = el("verified-bar");
  if (isConn && st.ip_info && st.ip_info.verified) {
    const ip = st.ip_info;
    const cc = (ip.country_code || "").toUpperCase();
    const countryDict = COUNTRY_NAMES[currentLang] || COUNTRY_NAMES["zh-CN"];
    const countryLabel = countryDict[cc] || ip.country_name || cc || t("geo.unknown");
    const locParts = [ip.city, ip.region].filter((x) => x && x.trim());
    const locText = locParts.length ? locParts.join(", ") : (ip.country_name || cc || ip.ip);

    el("geo-country").textContent = countryLabel;
    el("geo-loc").textContent = `${locText} · ${ip.ip}`;
    geoBar.classList.remove("hidden");

    vbar.classList.remove("hidden");
    const ms = st.current_delay_ms ? `${st.current_delay_ms}ms` : "";
    el("verified-meta").textContent = `${ms} · ${st.current_node || ""}`;
  } else {
    geoBar.classList.add("hidden");
    vbar.classList.add("hidden");
  }

  // Home App Icon Status Grid
  renderHomeAppIcons(st.app_status_items || []);

  // Settings Per-app Global + TUN
  el("toggle-per-app").checked = !!cfg.per_app_global_enabled;
  renderAppChips(cfg.app_rules || []);

  // Region pills
  document.querySelectorAll("#region-pills .pill").forEach((p) => {
    p.classList.toggle("active", p.dataset.region === (cfg.selected_region || "JP"));
  });

  // Mode segmented control
  document.querySelectorAll("#mode-segment .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === (st.proxy_mode || cfg.proxy_mode || "rule"));
  });

  // Toggles
  el("toggle-sysproxy").checked = !!cfg.system_proxy_enabled;
  el("toggle-tun").checked = !!cfg.tun_enabled;

  // Live telemetry & Traffic accounting
  el("live-up").textContent = formatBps(st.up_bps);
  el("live-down").textContent = formatBps(st.down_bps);
  el("live-session-total").textContent = formatBytes((st.session_up_bytes || 0) + (st.session_down_bytes || 0));
  el("live-monthly-total").textContent = formatBytes((st.monthly_up_bytes || 0) + (st.monthly_down_bytes || 0));
  el("live-current-node").textContent = st.current_node || "-";
  el("live-dl-time").textContent = st.dl_testing ? t("tel.testing") : (st.last_dl_test_time ? `(${st.last_dl_test_time})` : "");
  el("live-fastest-node").textContent = st.fastest_node_name || (isConn ? t("tel.waitTest") : "-");
  const mbpsBadge = el("live-fastest-mbps");
  if (st.fastest_download_mbps != null && st.fastest_node_name) {
    mbpsBadge.textContent = `${st.fastest_download_mbps} MB/s`;
    mbpsBadge.classList.remove("hidden");
  } else {
    mbpsBadge.classList.add("hidden");
  }

  // Subscription card
  renderSubscriptions();
  // Records
  renderRecords();
  // Settings
  renderSettings(cfg, st);
}

function renderHomeAppIcons(items) {
  const box = el("home-app-icons");
  box.innerHTML = "";
  if (!items.length) {
    box.innerHTML = `<span class="card-desc">${t("apps.empty")}</span>`;
    return;
  }
  items.forEach((item) => {
    const tile = document.createElement("div");
    tile.className = "app-icon-tile";
    tile.title = `${item.display_name}\n${item.exe_path}\n${t("apps.statusPrefix")}${item.status_text}`;

    const iconHtml = item.icon_data_uri
      ? `<img src="${item.icon_data_uri}" alt="" />`
      : `<span class="icon-fallback">${(item.display_name || "?").slice(0, 1).toUpperCase()}</span>`;

    const badgeClass = item.ip_ready ? "ok" : "fail";
    const badgeChar = item.ip_ready ? "✓" : "✕";

    tile.innerHTML = `
      <div class="icon-wrap">
        ${iconHtml}
        <span class="status-badge ${badgeClass}">${badgeChar}</span>
      </div>
      <div class="tile-info">
        <span class="tile-name">${item.display_name}</span>
        <span class="tile-sub ${badgeClass}">${item.status_text}</span>
      </div>
    `;
    box.appendChild(tile);
  });
}

function renderAppChips(rules) {
  const box = el("app-chips");
  box.innerHTML = "";
  if (!rules.length) {
    box.innerHTML = `<span class="card-desc">${t("set.chipsEmpty")}</span>`;
    return;
  }
  rules.forEach((r) => {
    const chip = document.createElement("span");
    chip.className = "chip" + (r.enabled ? "" : " disabled");
    const label = document.createElement("span");
    label.textContent = r.display_name + (r.match_type === "dir_regex" ? t("set.dirSuffix") : "");
    label.style.cursor = "pointer";
    label.title = r.exe_path + t("set.chipTip");
    label.onclick = async () => {
      const res = await api.toggle_app_rule(r.id, !r.enabled);
      if (res.ok) { state.config.app_rules = res.app_rules; renderAll(); }
    };
    const del = document.createElement("button");
    del.textContent = "×";
    del.onclick = async () => {
      const res = await api.remove_app_rule(r.id);
      if (res.ok) { state.config.app_rules = res.app_rules; renderAll(); }
    };
    chip.appendChild(label);
    chip.appendChild(del);
    box.appendChild(chip);
  });
}

function renderSubscriptions() {
  const subs = state.subscriptions || [];
  const active = subs.find((s) => s.active) || subs[0];
  const info = el("sub-info");
  if (!active) {
    info.textContent = t("sub.none");
    el("btn-update-sub").disabled = true;
    el("btn-rollback-sub").disabled = true;
    return;
  }
  info.innerHTML = `${t("sub.infoName")}<b>${active.name}</b><br/>${t("sub.infoCount")}${active.node_count}${t("sub.infoUnit")} · ${t("sub.infoFmt")}${active.source_format}<br/>${t("sub.infoTime")}${active.updated_at}`;
  el("btn-update-sub").disabled = !active.has_url;
  el("btn-rollback-sub").disabled = !active.has_history;
}

function renderRecords() {
  const st = state.status || {};
  const kv = el("status-kv");
  const ip = st.ip_info || {};
  kv.innerHTML = `
    <div class="kv-item"><div class="kv-k">${t("logs.kvNode")}</div><div class="kv-v">${st.current_node || "-"}</div></div>
    <div class="kv-item"><div class="kv-k">${t("logs.kvIp")}</div><div class="kv-v">${ip.ip ? `${ip.ip} (${ip.country_code || "?"})` : "-"}</div></div>
    <div class="kv-item"><div class="kv-k">${t("logs.kvKernel")}</div><div class="kv-v">${st.kernel_running ? t("logs.kvRunning") : t("logs.kvStopped")} · ${st.proxy_mode || "-"}</div></div>
    <div class="kv-item"><div class="kv-k">${t("logs.kvBlacklist")}</div><div class="kv-v">${st.blacklisted_count || 0} ${t("logs.kvBlacklisted")} · ${t("logs.kvCooldown")} ${st.cooldown_remaining_sec || 0}s</div></div>
  `;

  const swBox = el("switch-list");
  const switches = state.switches || [];
  swBox.innerHTML = switches.length
    ? switches.map((s) => `<div class="switch-row"><b>${s.timestamp}</b> [${s.reason}] ${s.old_node} → <b>${s.new_node}</b> (${s.delay_ms || "-"}ms) · ${s.message}</div>`).join("")
    : `<div class="card-desc">${t("logs.noSwitches")}</div>`;

  const logBox = el("raw-logs");
  const logs = state.logs || [];
  logBox.innerHTML = logs.map((l) => `[${l.ts}] [${l.level}] [${l.component}] ${l.msg}`).join("<br/>");
}

function renderSettings(cfg, st = {}) {
  const spd = cfg.speed_test || {};
  const iv = cfg.ip_verify || {};
  el("cfg-language").value = cfg.language || currentLang;
  el("toggle-autostart").checked = !!(st.auto_start_enabled ?? cfg.auto_start);
  el("cfg-auto-sysproxy").checked = cfg.auto_disable_sysproxy_on_tun !== false;
  el("cfg-kill-switch").checked = cfg.kill_switch_enabled !== false;
  el("cfg-strict-ip").checked = iv.strict_mode !== false;
  el("cfg-timeout").value = spd.timeout_ms || 3000;
  el("cfg-concurrency").value = spd.concurrency || 6;
  el("cfg-improve-ms").value = spd.min_improve_ms || 80;
  el("cfg-cooldown").value = spd.cooldown_sec || 300;
  el("cfg-inc-regex").value = cfg.custom_include_regex || "";
  el("cfg-exc-regex").value = cfg.custom_exclude_regex || "";
}

async function refreshState() {
  if (!api) return;
  const full = await api.get_initial_state();
  state = full;
  renderAll();
}

async function changeLanguage(lang) {
  const res = await api.set_language(lang);
  if (res && res.ok) {
    applyI18n(res.language);
  }
  await refreshState();
}

function bindEvents() {
  document.querySelectorAll(".tab").forEach((t) => {
    t.onclick = () => switchTab(t.dataset.tab);
  });

  el("btn-lang-toggle").onclick = async () => {
    const next = currentLang === "en" ? "zh-CN" : "en";
    await changeLanguage(next);
  };

  el("cfg-language").onchange = async (e) => {
    await changeLanguage(e.target.value);
  };

  el("btn-goto-app-settings").onclick = () => switchTab("settings");

  // Dual Connection Switches
  el("switch-strict-app").onchange = async (e) => {
    showError("");
    const wantOn = e.target.checked;
    el("switch-strict-app").disabled = true;
    el("switch-web-rule").disabled = true;
    const res = wantOn ? await api.connect_strict_app() : await api.disconnect();
    if (!res.ok) showError(res.error || t("err.connectFail"), !!res.need_admin);
    await refreshState();
  };

  el("switch-web-rule").onchange = async (e) => {
    showError("");
    const wantOn = e.target.checked;
    el("switch-strict-app").disabled = true;
    el("switch-web-rule").disabled = true;
    const res = wantOn ? await api.connect_web_rule() : await api.disconnect();
    if (!res.ok) showError(res.error || t("err.connectFail"), !!res.need_admin);
    await refreshState();
  };

  el("btn-uac-relaunch").onclick = async () => {
    await api.request_admin_relaunch();
  };

  // Per-app toggle (now in Settings)
  el("toggle-per-app").onchange = async (e) => {
    showError("");
    const res = await api.set_per_app_global_enabled(e.target.checked);
    if (!res.ok) {
      e.target.checked = !e.target.checked;
      showError(res.error, !!res.need_admin);
    }
    await refreshState();
  };

  // Region pills
  document.querySelectorAll("#region-pills .pill").forEach((p) => {
    p.onclick = async () => {
      showError("");
      await api.set_region(p.dataset.region);
      await refreshState();
    };
  });

  el("btn-retest").onclick = async () => {
    showError("");
    const res = await api.retest_speed();
    if (!res.ok) showError(res.error || t("err.speedFail"));
    await refreshState();
  };

  // Mode segment
  document.querySelectorAll("#mode-segment .seg-btn").forEach((b) => {
    b.onclick = async () => {
      showError("");
      const res = await api.set_proxy_mode(b.dataset.mode);
      if (!res.ok) showError(res.error);
      await refreshState();
    };
  });

  // Toggles
  el("toggle-sysproxy").onchange = async (e) => {
    showError("");
    const res = await api.set_system_proxy(e.target.checked);
    if (!res.ok) { e.target.checked = !e.target.checked; showError(res.error); }
    await refreshState();
  };

  el("toggle-tun").onchange = async (e) => {
    showError("");
    const res = await api.set_tun_enabled(e.target.checked);
    if (!res.ok) { e.target.checked = !e.target.checked; showError(res.error, !!res.need_admin); }
    await refreshState();
  };

  // Subscriptions
  el("btn-import-sub").onclick = async () => {
    showError("");
    const src = el("sub-source").value.trim();
    const name = el("sub-name").value.trim();
    if (!src) return showError(t("err.pasteSub"));
    el("btn-import-sub").disabled = true;
    const res = await api.import_subscription(src, name);
    el("btn-import-sub").disabled = false;
    if (!res.ok) showError(res.error || t("err.importFail"));
    else el("sub-source").value = "";
    await refreshState();
  };

  el("btn-update-sub").onclick = async () => {
    showError("");
    const res = await api.update_subscription();
    if (!res.ok) showError(res.error || t("err.updateFail"));
    await refreshState();
  };

  el("btn-rollback-sub").onclick = async () => {
    showError("");
    const res = await api.rollback_subscription();
    if (!res.ok) showError(res.error || t("err.rollbackFail"));
    await refreshState();
  };

  // App picker modal
  el("btn-open-app-modal").onclick = async () => {
    el("app-modal").classList.remove("hidden");
    el("app-search").value = "";
    runningAppsCache = await api.list_running_apps();
    renderPickerList("");
  };
  el("btn-close-modal").onclick = () => el("app-modal").classList.add("hidden");
  el("app-search").oninput = (e) => renderPickerList(e.target.value.trim().toLowerCase());
  el("btn-browse-exe").onclick = async () => {
    const res = await api.browse_exe_file();
    if (res.ok) {
      const mt = document.querySelector('input[name="match-type"]:checked').value;
      await api.add_app_rule(res.display_name, res.exe_path, mt, false, true);
      el("app-modal").classList.add("hidden");
      await refreshState();
    }
  };

  // Records & Settings
  el("btn-refresh-logs").onclick = refreshRecords;
  el("toggle-autostart").onchange = async (e) => {
    showError("");
    const res = await api.set_auto_start(e.target.checked);
    if (!res.ok) {
      e.target.checked = !e.target.checked;
      showError(res.error || t("err.autostartFail"), !!res.need_admin);
    }
    await refreshState();
  };
  el("btn-save-settings").onclick = async () => {
    await api.update_advanced_settings({
      auto_disable_sysproxy_on_tun: el("cfg-auto-sysproxy").checked,
      kill_switch_enabled: el("cfg-kill-switch").checked,
      custom_include_regex: el("cfg-inc-regex").value,
      custom_exclude_regex: el("cfg-exc-regex").value,
      ip_verify: { strict_mode: el("cfg-strict-ip").checked },
      speed_test: {
        timeout_ms: Number(el("cfg-timeout").value || 3000),
        concurrency: Number(el("cfg-concurrency").value || 6),
        min_improve_ms: Number(el("cfg-improve-ms").value || 80),
        cooldown_sec: Number(el("cfg-cooldown").value || 300),
      },
    });
    await refreshState();
  };
}

function renderPickerList(query) {
  const list = el("app-picker-list");
  const filtered = runningAppsCache.filter((a) =>
    !query || a.display_name.toLowerCase().includes(query) || a.exe_path.toLowerCase().includes(query)
  );
  list.innerHTML = filtered.length
    ? ""
    : `<div class="card-desc">${t("modal.empty")}</div>`;
  filtered.slice(0, 40).forEach((app) => {
    const row = document.createElement("div");
    row.className = "app-pick-item";
    row.innerHTML = `<div><div><b>${app.display_name}</b></div><div class="app-pick-path">${app.exe_path}</div></div><span>+</span>`;
    row.onclick = async () => {
      const mt = document.querySelector('input[name="match-type"]:checked').value;
      await api.add_app_rule(app.display_name, app.exe_path, mt, false, true);
      el("app-modal").classList.add("hidden");
      await refreshState();
    };
    list.appendChild(row);
  });
}

async function refreshRecords() {
  if (!api) return;
  const rec = await api.get_records();
  state.switches = rec.switches;
  state.logs = rec.logs;
  state.status = rec.status;
  renderRecords();
}

window.addEventListener("pywebviewready", async () => {
  api = window.pywebview.api;
  bindEvents();
  await refreshState();
  setInterval(async () => {
    try {
      state.status = await api.get_status();
      renderAll();
    } catch (_) {}
  }, 1000);
});
