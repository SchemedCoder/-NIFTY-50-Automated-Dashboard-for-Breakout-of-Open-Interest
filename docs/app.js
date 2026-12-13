const POLL_SECONDS = 15;
let countdown = POLL_SECONDS;
let strikeViewMode = "chg"; // "chg" or "total"
let lastSignalKey = "";
let charts = {};

function fmtLakhs(val) {
  const abs = Math.abs(val);
  if (abs >= 1e7) return `${(val / 1e7).toFixed(2)} Cr`;
  if (abs >= 1e5) return `${(val / 1e5).toFixed(2)} L`;
  return val.toLocaleString("en-IN");
}

function beepAlert() {
  if (!document.getElementById("soundToggle").checked) return;
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = 880;
    gain.gain.value = 0.08;
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.25);
  } catch (_) {}
}

function renderBanner(snap) {
  const banner = document.getElementById("signalBanner");
  banner.className = "signal-banner";
  if (snap.signal_action === "BUY CE") banner.classList.add("bull");
  else if (snap.signal_action === "BUY PE") banner.classList.add("bear");
  else if (snap.signal_action.startsWith("WATCH")) banner.classList.add("watch");

  document.getElementById("signalAction").textContent =
    `${snap.symbol} AUTOTRENDER: ${snap.autotrender_signal || snap.signal_action} (${snap.signal_action})`;
  document.getElementById("signalMeta").textContent =
    `${snap.date_ist} ${snap.time_ist} IST | Expiry: ${snap.expiry_date} | Feed: ${snap.source}`;
  document.getElementById("signalSummary").textContent = snap.signal_summary;

  const setupEl = document.getElementById("tradeSetup");
  if (snap.trade_setup) {
    const ts = snap.trade_setup;
    setupEl.innerHTML = `
      <span><b>Contract:</b> ${ts.option_symbol} @ ₹${ts.entry_price.toFixed(2)}</span>
      <span class="bull-txt">Target: ₹${ts.target_price.toFixed(2)} (+${ts.target_points} pts / +₹${ts.expected_reward_inr.toLocaleString("en-IN")})</span>
      <span class="bear-txt">Strict SL: ₹${ts.stop_loss_price.toFixed(2)} (-${ts.stop_loss_points} pts / -₹${ts.max_risk_inr.toLocaleString("en-IN")})</span>
      <span><b>R:R</b> 1:${ts.risk_reward_ratio}</span>
    `;
  } else {
    setupEl.innerHTML = "";
  }

  const key = `${snap.symbol}-${snap.time_ist}-${snap.signal_action}`;
  if (key !== lastSignalKey && (snap.signal_action === "BUY CE" || snap.signal_action === "BUY PE")) {
    beepAlert();
  }
  lastSignalKey = key;
}

function renderKpis(snap) {
  const spotCls = snap.spot_change >= 0 ? "flash-bull" : "flash-bear";
  const vwapCls = snap.vwap_diff_pts >= 0 ? "flash-bull" : "flash-bear";
  const pcrCls = snap.pcr_oi >= 1.1 ? "flash-bull" : (snap.pcr_oi <= 0.85 ? "flash-bear" : "flash-warn");
  const doiCls = snap.atm_net_chg_oi >= 0 ? "flash-bull" : "flash-bear";

  const cards = [
    {
      label: "Spot Price",
      val: snap.spot_price.toLocaleString("en-IN", { minimumFractionDigits: 2 }),
      sub: `<span class="${snap.spot_change >= 0 ? "bull-txt" : "bear-txt"}">${snap.spot_change >= 0 ? "+" : ""}${snap.spot_change.toFixed(2)} (${snap.spot_change_pct.toFixed(2)}%)</span>`,
      cls: spotCls,
    },
    {
      label: "Intraday VWAP",
      val: snap.vwap.toLocaleString("en-IN", { minimumFractionDigits: 2 }),
      sub: `<span class="${snap.vwap_diff_pts >= 0 ? "bull-txt" : "bear-txt"}">${snap.vwap_diff_pts >= 0 ? "+" : ""}${snap.vwap_diff_pts.toFixed(1)} pts (${snap.vwap_diff_pct.toFixed(2)}%)</span>`,
      cls: vwapCls,
    },
    {
      label: "PCR / ΔOI PCR",
      val: `${snap.pcr_oi.toFixed(2)} / ${snap.pcr_chg_oi.toFixed(2)}`,
      sub: `<span class="${snap.pcr_chg_oi >= 1 ? "bull-txt" : "bear-txt"}">${snap.pcr_chg_oi >= 1 ? "Put Writers Dominant" : "Call Writers Dominant"}</span>`,
      cls: pcrCls,
    },
    {
      label: "OI Diff Breakout (PE - CE)",
      val: `${snap.atm_net_chg_oi >= 0 ? "+" : ""}${fmtLakhs(snap.atm_net_chg_oi)}`,
      sub: `<span class="${snap.oi_diff_breakout_status === "BULLISH_DIFF_BREAK" ? "bull-txt" : (snap.oi_diff_breakout_status === "BEARISH_DIFF_BREAK" ? "bear-txt" : "warn-txt")}">${snap.oi_diff_breakout_status || "INSIDE_RANGE"}</span> | PE ${fmtLakhs(snap.atm_pe_chg_oi)} / CE ${fmtLakhs(snap.atm_ce_chg_oi)}`,
      cls: doiCls,
    },
    {
      label: `ATM ${snap.atm_strike} CE / PE`,
      val: `₹${snap.atm_ce_ltp.toFixed(1)} / ₹${snap.atm_pe_ltp.toFixed(1)}`,
      sub: `CE IV ${snap.atm_ce_iv.toFixed(1)}% | PE IV ${snap.atm_pe_iv.toFixed(1)}%`,
      cls: "",
    },
    {
      label: "OI Walls (Sup / Res)",
      val: `${snap.max_pe_oi_strike} / ${snap.max_ce_oi_strike}`,
      sub: `Max Pain: <b>${snap.max_pain_strike}</b>`,
      cls: "",
    },
    {
      label: "SMC OI Breakout Regime",
      val: (snap.smc_breakout_type || snap.buildup_regime).replaceAll("_", " "),
      sub: `Buildup: <b>${snap.buildup_regime}</b> | VIX: <b>${snap.india_vix ?? "N/A"}</b>`,
      cls: snap.oi_trap_warning ? "flash-warn" : ((snap.smc_breakout_type || "").includes("BREAKOUT") ? "flash-bull" : ((snap.smc_breakout_type || "").includes("BREAKDOWN") ? "flash-bear" : "")),
    },
  ];

  document.getElementById("kpiGrid").innerHTML = cards
    .map(
      (c) => `<div class="kpi-card ${c.cls}">
        <div class="kpi-label">${c.label}</div>
        <div class="kpi-value">${c.val}</div>
        <div class="kpi-sub">${c.sub}</div>
      </div>`
    )
    .join("");
}

function upsertChart(id, config) {
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(document.getElementById(id), config);
}

function renderIntradayCharts(historyPoints, scope, diffThresh = 500000) {
  const labels = historyPoints.map((p) => p.time_ist);
  const peKey = scope === "atm" ? "atm_pe_chg_oi" : "total_pe_chg_oi";
  const ceKey = scope === "atm" ? "atm_ce_chg_oi" : "total_ce_chg_oi";
  const netKey = scope === "atm" ? "atm_net_chg_oi" : "net_chg_oi";

  const idx1130 = labels.indexOf("11:30");
  const annotations =
    idx1130 >= 0
      ? {
          rule1130: {
            type: "line",
            xMin: idx1130,
            xMax: idx1130,
            borderColor: "#f59e0b",
            borderWidth: 2,
            borderDash: [6, 4],
            label: { display: true, content: "11:30 AM Rule", color: "#fbbf24", backgroundColor: "rgba(15,23,42,0.85)" },
          },
        }
      : {};

  upsertChart("intradayOiChart", {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Put (PE) Change in OI",
          data: historyPoints.map((p) => p[peKey]),
          borderColor: "#10b981",
          backgroundColor: "rgba(16,185,129,0.12)",
          tension: 0.25,
          fill: true,
        },
        {
          label: "Call (CE) Change in OI",
          data: historyPoints.map((p) => p[ceKey]),
          borderColor: "#ef4444",
          backgroundColor: "rgba(239,68,68,0.10)",
          tension: 0.25,
          fill: true,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#e2e8f0" } }, annotation: { annotations } },
      scales: {
        x: { ticks: { color: "#94a3b8" }, grid: { color: "#1e293b" } },
        y: { ticks: { color: "#94a3b8", callback: (v) => fmtLakhs(v) }, grid: { color: "#1e293b" } },
      },
    },
  });

  const netData = historyPoints.map((p) => p[netKey]);
  upsertChart("netOiDiffChart", {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          type: "bar",
          label: "OI Difference (PE ΔOI - CE ΔOI)",
          data: netData,
          backgroundColor: netData.map((v) =>
            Math.abs(v) >= diffThresh ? (v >= 0 ? "#22c55e" : "#ef4444") : (v >= 0 ? "rgba(16,185,129,0.55)" : "rgba(239,68,68,0.55)")
          ),
        },
        {
          type: "line",
          label: "Difference Curve",
          data: netData,
          borderColor: "#f8fafc",
          borderWidth: 1.5,
          pointRadius: netData.map((v) => (Math.abs(v) >= diffThresh ? 4 : 0)),
          pointBackgroundColor: "#fbbf24",
          tension: 0.2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: "#e2e8f0" } },
        annotation: {
          annotations: {
            posBreak: { type: "line", yMin: diffThresh, yMax: diffThresh, borderColor: "#fbbf24", borderDash: [4, 4], borderWidth: 1.5 },
            negBreak: { type: "line", yMin: -diffThresh, yMax: -diffThresh, borderColor: "#fbbf24", borderDash: [4, 4], borderWidth: 1.5 },
          },
        },
      },
      scales: {
        x: { ticks: { color: "#94a3b8" }, grid: { display: false } },
        y: { ticks: { color: "#94a3b8", callback: (v) => fmtLakhs(v) }, grid: { color: "#1e293b" } },
      },
    },
  });
}

function renderStrikeAndVwapCharts(snap, historyPoints) {
  const step = snap.symbol === "BANKNIFTY" ? 100 : 50;
  const near = snap.strikes.filter((s) => Math.abs(s.strike - snap.atm_strike) <= 8 * step);
  const labels = near.map((s) => s.strike);
  const isChg = strikeViewMode === "chg";

  upsertChart("strikeOiChart", {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: isChg ? "PE Change in OI" : "Total PE OI",
          data: near.map((s) => (isChg ? s.pe_chg_oi : s.pe_oi)),
          backgroundColor: "#10b981",
        },
        {
          label: isChg ? "CE Change in OI" : "Total CE OI",
          data: near.map((s) => (isChg ? s.ce_chg_oi : s.ce_oi)),
          backgroundColor: "#ef4444",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#e2e8f0" } } },
      scales: {
        x: { ticks: { color: "#94a3b8" }, grid: { display: false } },
        y: { ticks: { color: "#94a3b8", callback: (v) => fmtLakhs(v) }, grid: { color: "#1e293b" } },
      },
    },
  });

  const series = snap.vwap_series && snap.vwap_series.length ? snap.vwap_series : historyPoints;
  upsertChart("vwapChart", {
    type: "line",
    data: {
      labels: series.map((p) => p.time_ist),
      datasets: [
        {
          label: "Spot Price",
          data: series.map((p) => p.close ?? p.spot_price),
          borderColor: "#38bdf8",
          tension: 0.2,
          pointRadius: 1.5,
        },
        {
          label: "Intraday VWAP",
          data: series.map((p) => p.vwap),
          borderColor: "#f59e0b",
          borderDash: [5, 3],
          tension: 0.2,
          pointRadius: 0,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#e2e8f0" } } },
      scales: {
        x: { ticks: { color: "#94a3b8" }, grid: { display: false } },
        y: { ticks: { color: "#94a3b8" }, grid: { color: "#1e293b" } },
      },
    },
  });
}

function renderAutoTrenderTable(historyPoints, scope) {
  const tbody = document.getElementById("autotrenderBody");
  if (!tbody) return;
  const recent = [...historyPoints].reverse().slice(0, 20);
  tbody.innerHTML = recent
    .map((p) => {
      const ceD = scope === "atm" ? (p.atm_ce_chg_oi ?? 0) : (p.total_ce_chg_oi ?? 0);
      const peD = scope === "atm" ? (p.atm_pe_chg_oi ?? 0) : (p.total_pe_chg_oi ?? 0);
      const diffD = scope === "atm" ? (p.atm_net_chg_oi ?? 0) : (p.net_chg_oi ?? 0);
      const sig = p.autotrender_signal || p.signal_action || "NO TRADE";
      const sigCls = sig.includes("BUY") ? "badge-pass" : (sig.includes("SELL") ? "badge-fail" : "badge-wait");
      const diffCls = diffD >= 0 ? "bull-txt" : "bear-txt";
      return `<tr>
        <td><b>${p.time_ist}</b></td>
        <td>${Number(p.spot_price).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</td>
        <td>${Number(p.vwap).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</td>
        <td class="${ceD >= 0 ? "bear-txt" : "bull-txt"}">${fmtLakhs(ceD)}</td>
        <td class="${peD >= 0 ? "bull-txt" : "bear-txt"}">${fmtLakhs(peD)}</td>
        <td class="${diffCls}"><b>${diffD >= 0 ? "+" : ""}${fmtLakhs(diffD)}</b></td>
        <td>${Number(p.pcr_chg_oi ?? 1).toFixed(2)}</td>
        <td>${p.oi_diff_breakout_status || "INSIDE_RANGE"}</td>
        <td><span class="badge ${sigCls}">${sig}</span></td>
      </tr>`;
    })
    .join("");
}

function renderTables(snap) {
  document.getElementById("rulesBody").innerHTML = snap.rules
    .map(
      (r) => `<tr>
        <td><b>#${r.rule_number}</b> ${r.name}</td>
        <td><span class="badge ${r.passed ? "badge-pass" : "badge-wait"}">${r.passed ? "PASS" : "WAIT"} (${r.status_label})</span></td>
        <td>${r.detail}</td>
      </tr>`
    )
    .join("");

  const step = snap.symbol === "BANKNIFTY" ? 100 : 50;
  const rows = snap.strikes.filter((s) => Math.abs(s.strike - snap.atm_strike) <= 5 * step);
  document.getElementById("chainBody").innerHTML = rows
    .map(
      (s) => `<tr class="${s.strike === snap.atm_strike ? "atm-row" : ""}">
        <td>${fmtLakhs(s.ce_oi)}</td>
        <td class="${s.ce_chg_oi >= 0 ? "bear-txt" : "bull-txt"}">${fmtLakhs(s.ce_chg_oi)}</td>
        <td>₹${s.ce_ltp.toFixed(1)}</td>
        <td><b>${s.strike}</b></td>
        <td>₹${s.pe_ltp.toFixed(1)}</td>
        <td class="${s.pe_chg_oi >= 0 ? "bull-txt" : "bear-txt"}">${fmtLakhs(s.pe_chg_oi)}</td>
        <td>${fmtLakhs(s.pe_oi)}</td>
      </tr>`
    )
    .join("");
}

async function loadSimProfiles(symbol) {
  try {
    const res = await fetch(`data/sim_profiles.json?t=${Date.now()}`);
    if (!res.ok) return;
    const json = await res.json();
    const matching = (json.profiles || []).filter((p) => p.symbol === symbol);
    if (!matching.length) return;

    const sel = document.getElementById("profileSelect");
    const prev = sel.value;
    sel.innerHTML = matching
      .map((p) => `<option value="${p.profile_id}">${p.profile_name}</option>`)
      .join("");
    if (prev && matching.some((p) => p.profile_id === prev)) sel.value = prev;

    const renderSelected = () => {
      const rep = matching.find((p) => p.profile_id === sel.value) || matching[0];
      const pnlCls = rep.net_pnl_inr >= 0 ? "bull-txt" : "bear-txt";
      document.getElementById("simProfileSummary").innerHTML = `
        <div class="kpi-card"><div class="kpi-label">Profile</div><div class="kpi-value" style="font-size:15px">${rep.profile_name}</div><div class="kpi-sub">${rep.description}</div></div>
        <div class="kpi-card"><div class="kpi-label">Simulated Net P&L</div><div class="kpi-value ${pnlCls}">₹${rep.net_pnl_inr.toLocaleString("en-IN")}</div><div class="kpi-sub">${rep.return_pct >= 0 ? "+" : ""}${rep.return_pct}% (${rep.net_pnl_points >= 0 ? "+" : ""}${rep.net_pnl_points} pts)</div></div>
        <div class="kpi-card"><div class="kpi-label">Capital (Start → End)</div><div class="kpi-value" style="font-size:16px">₹${rep.starting_capital_inr.toLocaleString("en-IN")} → ₹${rep.ending_capital_inr.toLocaleString("en-IN")}</div><div class="kpi-sub">Scenario: ${rep.scenario}</div></div>
        <div class="kpi-card"><div class="kpi-label">Win Rate &amp; Trades</div><div class="kpi-value">${rep.win_rate_pct}%</div><div class="kpi-sub">${rep.wins}W / ${rep.losses}L (${rep.total_trades} total)</div></div>
      `;
      document.getElementById("simTradesBody").innerHTML = rep.trades.length
        ? rep.trades
            .map(
              (t) => `<tr>
                <td><b>${t.option_symbol}</b></td>
                <td>${t.entry_time}</td>
                <td>₹${t.entry_price.toFixed(2)}</td>
                <td>${t.exit_time || "-"}</td>
                <td>${t.exit_price != null ? "₹" + t.exit_price.toFixed(2) : "-"}</td>
                <td><span class="badge ${t.pnl_inr > 0 ? "badge-pass" : "badge-fail"}">${t.status}</span></td>
                <td class="${t.pnl_points >= 0 ? "bull-txt" : "bear-txt"}">${t.pnl_points >= 0 ? "+" : ""}${t.pnl_points}</td>
                <td class="${t.pnl_inr >= 0 ? "bull-txt" : "bear-txt"}">₹${t.pnl_inr.toLocaleString("en-IN")}</td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="8" style="text-align:center;color:#94a3b8;">No trades triggered under this profile/scenario.</td></tr>`;
    };

    sel.onchange = renderSelected;
    renderSelected();
  } catch (_) {}
}

async function loadDashboard() {
  const symbol = document.getElementById("symbolSelect").value;
  const scope = document.getElementById("scopeSelect").value;
  const ts = Date.now();
  try {
    const [latestRes, histRes] = await Promise.all([
      fetch(`data/${symbol}_latest.json?t=${ts}`),
      fetch(`data/${symbol}_history.json?t=${ts}`),
    ]);
    if (!latestRes.ok) throw new Error(`Missing data/${symbol}_latest.json`);
    const snap = await latestRes.json();
    const histJson = histRes.ok ? await histRes.json() : { points: [] };
    const points = histJson.points || [];

    renderBanner(snap);
    renderKpis(snap);
    renderIntradayCharts(points, scope, snap.oi_diff_breakout_threshold || 500000);
    renderStrikeAndVwapCharts(snap, points);
    renderAutoTrenderTable(points, scope);
    renderTables(snap);
    loadSimProfiles(symbol);
    window.__lastSnap = snap;
    window.__lastPoints = points;
  } catch (err) {
    document.getElementById("signalSummary").textContent = `Error loading dashboard data: ${err.message}`;
  }
}

document.getElementById("symbolSelect").addEventListener("change", () => { countdown = POLL_SECONDS; loadDashboard(); });
document.getElementById("scopeSelect").addEventListener("change", () => {
  if (window.__lastPoints) {
    const scope = document.getElementById("scopeSelect").value;
    renderIntradayCharts(
      window.__lastPoints,
      scope,
      window.__lastSnap?.oi_diff_breakout_threshold || 500000
    );
    renderAutoTrenderTable(window.__lastPoints, scope);
  }
});
document.getElementById("refreshBtn").addEventListener("click", () => { countdown = POLL_SECONDS; loadDashboard(); });

document.getElementById("btnStrikeChg").addEventListener("click", () => {
  strikeViewMode = "chg";
  document.getElementById("btnStrikeChg").classList.add("active");
  document.getElementById("btnStrikeTotal").classList.remove("active");
  if (window.__lastSnap) renderStrikeAndVwapCharts(window.__lastSnap, window.__lastPoints || []);
});
document.getElementById("btnStrikeTotal").addEventListener("click", () => {
  strikeViewMode = "total";
  document.getElementById("btnStrikeTotal").classList.add("active");
  document.getElementById("btnStrikeChg").classList.remove("active");
  if (window.__lastSnap) renderStrikeAndVwapCharts(window.__lastSnap, window.__lastPoints || []);
});

setInterval(() => {
  countdown -= 1;
  if (countdown <= 0) {
    countdown = POLL_SECONDS;
    loadDashboard();
  }
  document.getElementById("countdown").textContent = countdown;
}, 1000);

loadDashboard();
