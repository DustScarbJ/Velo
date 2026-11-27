let api = null;
let state = { status: {}, config: {}, subscriptions: [], switches: [], logs: [] };
let runningAppsCache = [];

const COUNTRY_ZH = {
  JP: "日本",
  HK: "香港",
  SG: "新加坡",
  US: "美国",
  TW: "台湾",
  KR: "韩国",
  GB: "英国",
  DE: "德国",
};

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

  // Top bar
  const dot = el("brand-dot");
  dot.className = "brand-dot " + (st.state || "");
  const adminPill = el("admin-pill");
  adminPill.textContent = st.is_admin ? "管理员" : "";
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
    disconnected: "未连接",
    connecting: "正在连接并严格校验...",
    connected: prof === "strict_app" ? "已连接（严格软件全局 + TUN）" : "已连接（普通网站规则代理）",
    recovering: "节点异常，自动切换中...",
    error: "连接未通过校验",
  };
  el("status-title").textContent = titleMap[st.state] || "未连接";
  el("status-sub").textContent = st.step_message || "导入订阅后选择下方任意一种连接方式";

  // Google-style GeoIP location bar
  const geoBar = el("geo-bar");
  const vbar = el("verified-bar");
  if (isConn && st.ip_info && st.ip_info.verified) {
    const ip = st.ip_info;
    const cc = (ip.country_code || "").toUpperCase();
    const countryLabel = COUNTRY_ZH[cc] || ip.country_name || cc || "未知";
    const locParts = [ip.city, ip.region].filter((x) => x && x.trim());
    const locText = locParts.length ? locParts.join("，") : (ip.country_name || cc || ip.ip);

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
  el("live-dl-time").textContent = st.dl_testing ? "(测速中...)" : (st.last_dl_test_time ? `(${st.last_dl_test_time})` : "");
  el("live-fastest-node").textContent = st.fastest_node_name || (isConn ? "等待首次测速..." : "-");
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
    box.innerHTML = '<span class="card-desc">尚未指定软件，点击右上角“管理”添加</span>';
    return;
  }
  items.forEach((item) => {
    const tile = document.createElement("div");
    tile.className = "app-icon-tile";
    tile.title = `${item.display_name}\n${item.exe_path}\n状态：${item.status_text}`;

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
    box.innerHTML = '<span class="card-desc">尚未添加指定软件，点击下方“选择软件”添加</span>';
    return;
  }
  rules.forEach((r) => {
    const chip = document.createElement("span");
    chip.className = "chip" + (r.enabled ? "" : " disabled");
    const label = document.createElement("span");
    label.textContent = r.display_name + (r.match_type === "dir_regex" ? " (目录)" : "");
    label.style.cursor = "pointer";
    label.title = r.exe_path + "\n点击切换启用状态";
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
    info.textContent = "暂无订阅，请在上方粘贴链接导入。";
    el("btn-update-sub").disabled = true;
    el("btn-rollback-sub").disabled = true;
    return;
  }
  info.innerHTML = `名称：<b>${active.name}</b><br/>节点数：${active.node_count} 个 · 格式：${active.source_format}<br/>更新时间：${active.updated_at}`;
  el("btn-update-sub").disabled = !active.has_url;
  el("btn-rollback-sub").disabled = !active.has_history;
}

function renderRecords() {
  const st = state.status || {};
  const kv = el("status-kv");
  const ip = st.ip_info || {};
  kv.innerHTML = `
    <div class="kv-item"><div class="kv-k">当前节点</div><div class="kv-v">${st.current_node || "-"}</div></div>
    <div class="kv-item"><div class="kv-k">出口 IP / 地区</div><div class="kv-v">${ip.ip ? `${ip.ip} (${ip.country_code || "?"})` : "-"}</div></div>
    <div class="kv-item"><div class="kv-k">内核状态</div><div class="kv-v">${st.kernel_running ? "运行中" : "未运行"} · ${st.proxy_mode || "-"}</div></div>
    <div class="kv-item"><div class="kv-k">黑名单 / 冷却</div><div class="kv-v">${st.blacklisted_count || 0} 个拉黑 · 冷却 ${st.cooldown_remaining_sec || 0}s</div></div>
  `;

  const swBox = el("switch-list");
  const switches = state.switches || [];
  swBox.innerHTML = switches.length
    ? switches.map((s) => `<div class="switch-row"><b>${s.timestamp}</b> [${s.reason}] ${s.old_node} → <b>${s.new_node}</b> (${s.delay_ms || "-"}ms) · ${s.message}</div>`).join("")
    : '<div class="card-desc">暂无切换记录</div>';

  const logBox = el("raw-logs");
  const logs = state.logs || [];
  logBox.innerHTML = logs.map((l) => `[${l.ts}] [${l.level}] [${l.component}] ${l.msg}`).join("<br/>");
}

function renderSettings(cfg, st = {}) {
  const spd = cfg.speed_test || {};
  const iv = cfg.ip_verify || {};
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

function bindEvents() {
  document.querySelectorAll(".tab").forEach((t) => {
    t.onclick = () => switchTab(t.dataset.tab);
  });

  el("btn-goto-app-settings").onclick = () => switchTab("settings");

  // Dual Connection Switches
  el("switch-strict-app").onchange = async (e) => {
    showError("");
    const wantOn = e.target.checked;
    el("switch-strict-app").disabled = true;
    el("switch-web-rule").disabled = true;
    const res = wantOn ? await api.connect_strict_app() : await api.disconnect();
    if (!res.ok) showError(res.error || "连接失败", !!res.need_admin);
    await refreshState();
  };

  el("switch-web-rule").onchange = async (e) => {
    showError("");
    const wantOn = e.target.checked;
    el("switch-strict-app").disabled = true;
    el("switch-web-rule").disabled = true;
    const res = wantOn ? await api.connect_web_rule() : await api.disconnect();
    if (!res.ok) showError(res.error || "连接失败", !!res.need_admin);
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
    if (!res.ok) showError(res.error || "测速失败");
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
    if (!src) return showError("请粘贴订阅链接或节点内容");
    el("btn-import-sub").disabled = true;
    const res = await api.import_subscription(src, name);
    el("btn-import-sub").disabled = false;
    if (!res.ok) showError(res.error || "导入失败");
    else el("sub-source").value = "";
    await refreshState();
  };

  el("btn-update-sub").onclick = async () => {
    showError("");
    const res = await api.update_subscription();
    if (!res.ok) showError(res.error || "更新失败");
    await refreshState();
  };

  el("btn-rollback-sub").onclick = async () => {
    showError("");
    const res = await api.rollback_subscription();
    if (!res.ok) showError(res.error || "回滚失败");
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
      showError(res.error || "设置开机自启失败", !!res.need_admin);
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
    : '<div class="card-desc">未找到匹配软件，可点击右上角“浏览 .exe”手动选择</div>';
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
