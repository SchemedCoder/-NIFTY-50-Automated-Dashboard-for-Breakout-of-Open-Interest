"""Real-Time Local Dashboard for the 5-Rule Intraday Options & Change in OI Strategy."""

from pathlib import Path
from typing import Dict, List
import altair as alt
import pandas as pd
import streamlit as st

from src.config import SYMBOLS, StrategyConfig, load_strategy_config, load_strategy_params_file
from src.fetchers import NSEFetcher, SASFetcher, SimulatorFetcher
from src.models import MarketSnapshot
from src.profiles import SIMULATION_PROFILES, run_profile_simulation
from src.storage import append_snapshot_to_history, export_web_dashboard_data, load_history_points
from src.strategy import evaluate_snapshot

st.set_page_config(
    page_title="NIFTY 50 — Live Intraday OI & Strategy Terminal",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

FLASH_CSS = """
<style>
@keyframes pulse-green {
  0% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); border-color: #10b981; }
  50% { box-shadow: 0 0 22px 4px rgba(16, 185, 129, 0.45); border-color: #34d399; }
  100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); border-color: #10b981; }
}
@keyframes pulse-red {
  0% { box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.7); border-color: #ef4444; }
  50% { box-shadow: 0 0 22px 4px rgba(239, 68, 68, 0.45); border-color: #f87171; }
  100% { box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.7); border-color: #ef4444; }
}
@keyframes pulse-amber {
  0% { box-shadow: 0 0 0 0 rgba(245, 158, 11, 0.6); border-color: #f59e0b; }
  50% { box-shadow: 0 0 18px 3px rgba(245, 158, 11, 0.35); border-color: #fbbf24; }
  100% { box-shadow: 0 0 0 0 rgba(245, 158, 11, 0.6); border-color: #f59e0b; }
}
@keyframes ticker-blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.42; }
}
.signal-banner {
  padding: 16px 20px;
  border-radius: 12px;
  border: 2px solid #334155;
  margin-bottom: 14px;
  background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
  color: #f8fafc;
}
.signal-bull { animation: pulse-green 1.5s infinite; background: linear-gradient(135deg, #052e16 0%, #064e3b 100%); }
.signal-bear { animation: pulse-red 1.5s infinite; background: linear-gradient(135deg, #450a0a 0%, #7f1d1d 100%); }
.signal-watch { animation: pulse-amber 1.8s infinite; background: linear-gradient(135deg, #451a03 0%, #78350f 100%); }
.live-dot {
  display: inline-block; width: 10px; height: 10px; border-radius: 50%;
  background: #22c55e; margin-right: 8px; animation: ticker-blink 1s infinite;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.kpi-card {
  background: #0f172a;
  border: 1px solid #1e293b;
  border-radius: 10px;
  padding: 12px 14px;
  color: #e2e8f0;
}
.kpi-flash-bull { animation: pulse-green 2.0s infinite; border-width: 1.5px; }
.kpi-flash-bear { animation: pulse-red 2.0s infinite; border-width: 1.5px; }
.kpi-flash-warn { animation: pulse-amber 2.2s infinite; border-width: 1.5px; }
.kpi-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: #94a3b8; }
.kpi-value { font-size: 20px; font-weight: 700; margin: 4px 0 2px 0; color: #f8fafc; }
.kpi-sub { font-size: 12px; color: #cbd5e1; }
.bull-txt { color: #34d399; font-weight: 600; }
.bear-txt { color: #f87171; font-weight: 600; }
.warn-txt { color: #fbbf24; font-weight: 600; }
</style>
"""
st.markdown(FLASH_CSS, unsafe_allow_html=True)


def fmt_lakhs(val: int) -> str:
    abs_v = abs(val)
    if abs_v >= 10_000_000:
        return f"{val / 10_000_000:+.2f} Cr"
    if abs_v >= 100_000:
        return f"{val / 100_000:+.2f} L"
    return f"{val:+,}"


def fetch_and_evaluate(
    symbol: str,
    feed_mode: str,
    cfg: StrategyConfig,
    seed_history_if_empty: bool = True,
) -> tuple[MarketSnapshot, List[Dict]]:
    """Fetch live or simulated payload, evaluate 5 rules, and maintain intraday history."""
    hist_dir = Path("data/history")
    web_dir = Path("docs/data")

    if feed_mode.startswith("Simulator"):
        if "Bearish" in feed_mode:
            scenario = "bearish_breakdown"
        elif "Trap" in feed_mode:
            scenario = "oi_trap_whipsaw"
        else:
            scenario = "bullish_crossover"
        if "sim_obj" not in st.session_state or st.session_state.get("sim_scenario") != scenario:
            sim = SimulatorFetcher(step_index=None, scenario=scenario)
            st.session_state["sim_obj"] = sim
            st.session_state["sim_scenario"] = scenario
            if seed_history_if_empty:
                for p in sim.generate_full_session_history(symbol, upto_step=27):
                    s = evaluate_snapshot(
                        symbol=p.symbol,
                        timestamp_dt=p.timestamp_dt,
                        source=p.source,
                        expiry_date=p.expiry_date,
                        spot_price=p.spot_price,
                        prev_close=p.prev_close,
                        vwap=p.vwap,
                        vwap_source=p.vwap_source,
                        strikes=p.strikes,
                        cfg=cfg,
                        india_vix=p.india_vix,
                        vwap_series=p.vwap_series,
                    )
                    append_snapshot_to_history(s, history_dir=hist_dir)
        payload = st.session_state["sim_obj"].fetch(symbol)
    else:
        try:
            fetcher = SASFetcher() if feed_mode.startswith("SAS") else NSEFetcher()
            payload = fetcher.fetch(symbol)
        except Exception as exc:
            st.warning(f"Live feed ({feed_mode}) unavailable: {exc}. Falling back to Simulator.")
            sim = SimulatorFetcher(step_index=31, scenario="bullish_crossover")
            payload = sim.fetch(symbol)
            payload.source = f"simulator_fallback ({type(exc).__name__})"

    snap = evaluate_snapshot(
        symbol=payload.symbol,
        timestamp_dt=payload.timestamp_dt,
        source=payload.source,
        expiry_date=payload.expiry_date,
        spot_price=payload.spot_price,
        prev_close=payload.prev_close,
        vwap=payload.vwap,
        vwap_source=payload.vwap_source,
        strikes=payload.strikes,
        cfg=cfg,
        india_vix=payload.india_vix,
        vwap_series=payload.vwap_series,
    )
    history_points = append_snapshot_to_history(snap, history_dir=hist_dir)
    if not history_points:
        history_points = load_history_points(hist_dir / f"{snap.symbol}_{snap.date_ist}.json")
    export_web_dashboard_data(snap, history_points, web_data_dir=web_dir)
    return snap, history_points


def render_flashing_banner(snap: MarketSnapshot) -> None:
    css_cls = "signal-banner"
    if snap.signal_action in ("BUY CE",):
        css_cls += " signal-bull"
    elif snap.signal_action in ("BUY PE",):
        css_cls += " signal-bear"
    elif snap.signal_action.startswith("WATCH"):
        css_cls += " signal-watch"

    setup_html = ""
    if snap.trade_setup:
        ts = snap.trade_setup
        setup_html = (
            f"<div style='margin-top:8px; font-size:14px;'>"
            f"<b>Contract:</b> {ts.option_symbol} @ <b>₹{ts.entry_price:.2f}</b> &nbsp;|&nbsp; "
            f"<span class='bull-txt'>Target: ₹{ts.target_price:.2f} (+{ts.target_points:.0f} pts / +₹{ts.expected_reward_inr:,.0f})</span> &nbsp;|&nbsp; "
            f"<span class='bear-txt'>Strict SL: ₹{ts.stop_loss_price:.2f} (-{ts.stop_loss_points:.0f} pts / -₹{ts.max_risk_inr:,.0f})</span> &nbsp;|&nbsp; "
            f"<b>R:R 1:{ts.risk_reward_ratio}</b>"
            f"</div>"
        )

    trap_html = (
        f"<div class='warn-txt' style='margin-top:6px;'>⚠️ {snap.oi_trap_warning}</div>"
        if snap.oi_trap_warning
        else ""
    )

    st.markdown(
        f"""
        <div class="{css_cls}">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap;">
                <div style="font-size:22px; font-weight:800;">
                    <span class="live-dot"></span>{snap.symbol} AUTOTRENDER: {snap.autotrender_signal} ({snap.signal_action})
                    <span style="font-size:13px; font-weight:500; margin-left:10px; opacity:0.85;">
                        ({snap.signal_strength}/5 Rules Met • {snap.market_phase})
                    </span>
                </div>
                <div style="font-size:13px; opacity:0.9;">
                    IST {snap.time_ist} | Expiry: {snap.expiry_date} | Feed: {snap.source}
                </div>
            </div>
            <div style="margin-top:6px; font-size:14px; opacity:0.95;">{snap.signal_summary}</div>
            {setup_html}
            {trap_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_flashing_kpis(snap: MarketSnapshot) -> None:
    spot_cls = "kpi-flash-bull" if snap.spot_change >= 0 else "kpi-flash-bear"
    vwap_cls = "kpi-flash-bull" if snap.vwap_diff_pts >= 0 else "kpi-flash-bear"
    pcr_cls = "kpi-flash-bull" if snap.pcr_oi >= 1.1 else ("kpi-flash-bear" if snap.pcr_oi <= 0.85 else "kpi-flash-warn")
    doi_cls = "kpi-flash-bull" if snap.atm_net_chg_oi > 0 else "kpi-flash-bear"

    vix_str = f"{snap.india_vix:.2f}" if snap.india_vix is not None else "N/A"

    cards = [
        (
            "Spot Price",
            f"{snap.spot_price:,.2f}",
            f"<span class='{'bull-txt' if snap.spot_change >= 0 else 'bear-txt'}'>{snap.spot_change:+.2f} ({snap.spot_change_pct:+.2f}%)</span>",
            spot_cls,
        ),
        (
            "Intraday VWAP",
            f"{snap.vwap:,.2f}",
            f"<span class='{'bull-txt' if snap.vwap_diff_pts >= 0 else 'bear-txt'}'>{snap.vwap_diff_pts:+.1f} pts ({snap.vwap_diff_pct:+.2f}%)</span>",
            vwap_cls,
        ),
        (
            "Overall PCR / ΔOI PCR",
            f"{snap.pcr_oi:.2f} / {snap.pcr_chg_oi:.2f}",
            f"<span class='{'bull-txt' if snap.pcr_chg_oi >= 1 else 'bear-txt'}'>{'Put Dominance' if snap.pcr_chg_oi >= 1 else 'Call Dominance'}</span>",
            pcr_cls,
        ),
        (
            "OI Diff Breakout (PE - CE)",
            fmt_lakhs(snap.atm_net_chg_oi),
            f"<span class='{'bull-txt' if snap.oi_diff_breakout_status == 'BULLISH_DIFF_BREAK' else ('bear-txt' if snap.oi_diff_breakout_status == 'BEARISH_DIFF_BREAK' else 'warn-txt')}'>{snap.oi_diff_breakout_status}</span> | PE {fmt_lakhs(snap.atm_pe_chg_oi)} / CE {fmt_lakhs(snap.atm_ce_chg_oi)}",
            doi_cls,
        ),
        (
            f"ATM {int(snap.atm_strike)} CE / PE",
            f"₹{snap.atm_ce_ltp:.1f} / ₹{snap.atm_pe_ltp:.1f}",
            f"CE IV {snap.atm_ce_iv:.1f}% | PE IV {snap.atm_pe_iv:.1f}%",
            "",
        ),
        (
            "OI Walls (Sup / Res)",
            f"{int(snap.max_pe_oi_strike)} / {int(snap.max_ce_oi_strike)}",
            f"Max Pain: <b>{int(snap.max_pain_strike)}</b>",
            "",
        ),
        (
            "SMC OI Breakout Regime",
            snap.smc_breakout_type.replace("_", " "),
            f"Buildup: <b>{snap.buildup_regime}</b> | VIX: <b>{vix_str}</b>",
            "kpi-flash-warn" if snap.oi_trap_warning else (
                "kpi-flash-bull" if "BREAKOUT" in snap.smc_breakout_type else (
                    "kpi-flash-bear" if "BREAKDOWN" in snap.smc_breakout_type else ""
                )
            ),
        ),
    ]

    html_cards = "".join(
        f"<div class='kpi-card {cls}'><div class='kpi-label'>{lbl}</div>"
        f"<div class='kpi-value'>{val}</div><div class='kpi-sub'>{sub}</div></div>"
        for lbl, val, sub, cls in cards
    )
    st.markdown(f"<div class='kpi-grid'>{html_cards}</div>", unsafe_allow_html=True)


def render_change_in_oi_charts(snap: MarketSnapshot, history_points: List[Dict], use_atm_scope: bool) -> None:
    """Render the video-style Intraday Change in OI timeline & Strike-wise Change in OI bars."""
    col1, col2 = st.columns([1.25, 1.0])

    with col1:
        st.subheader("📈 Intraday Change in Open Interest (ΔOI) Over Time")
        hist_df = pd.DataFrame(history_points)
        if not hist_df.empty:
            ce_col = "atm_ce_chg_oi" if use_atm_scope else "total_ce_chg_oi"
            pe_col = "atm_pe_chg_oi" if use_atm_scope else "total_pe_chg_oi"
            net_col = "atm_net_chg_oi" if use_atm_scope else "net_chg_oi"

            oi_melted = hist_df.melt(
                id_vars=["time_ist"],
                value_vars=[pe_col, ce_col],
                var_name="Side",
                value_name="ChangeInOI",
            )
            oi_melted["Side"] = oi_melted["Side"].map(
                {pe_col: "Put (PE) ΔOI [Support/Bullish]", ce_col: "Call (CE) ΔOI [Resistance/Bearish]"}
            )

            oi_lines = (
                alt.Chart(oi_melted)
                .mark_line(point=True, strokeWidth=2.5)
                .encode(
                    x=alt.X("time_ist:N", title="Time (IST)"),
                    y=alt.Y("ChangeInOI:Q", title="Change in Open Interest"),
                    color=alt.Color(
                        "Side:N",
                        scale=alt.Scale(
                            domain=["Put (PE) ΔOI [Support/Bullish]", "Call (CE) ΔOI [Resistance/Bearish]"],
                            range=["#10b981", "#ef4444"],
                        ),
                        legend=alt.Legend(orient="top"),
                    ),
                    tooltip=["time_ist", "Side", alt.Tooltip("ChangeInOI:Q", format=",")],
                )
                .properties(height=280)
            )

            # 11:30 AM vertical rule marker when present in timeline
            if "11:30" in hist_df["time_ist"].values:
                rule_1130 = (
                    alt.Chart(pd.DataFrame({"time_ist": ["11:30"]}))
                    .mark_rule(color="#f59e0b", strokeDash=[6, 4], strokeWidth=2)
                    .encode(x="time_ist:N")
                )
                oi_lines = oi_lines + rule_1130

            st.altair_chart(oi_lines, use_container_width=True)

            # Net Change in OI Difference Breakout chart (PE ΔOI - CE ΔOI)
            thresh_val = snap.oi_diff_breakout_threshold
            hist_df["diff_break"] = hist_df[net_col].abs() >= thresh_val
            net_base = alt.Chart(hist_df).encode(
                x=alt.X("time_ist:N", title="Time (IST)"),
                y=alt.Y(f"{net_col}:Q", title="Diff (PE ΔOI - CE ΔOI)"),
                tooltip=[
                    "time_ist",
                    alt.Tooltip(f"{net_col}:Q", format=","),
                    "oi_diff_breakout_status",
                    "pcr_chg_oi",
                    "signal_action",
                ],
            )
            net_bars = net_base.mark_bar().encode(
                color=alt.condition(
                    alt.datum[net_col] > 0,
                    alt.value("#10b981"),
                    alt.value("#ef4444"),
                )
            )
            net_line = net_base.mark_line(color="#e2e8f0", strokeWidth=2)
            thresh_df = pd.DataFrame({"y": [thresh_val, -thresh_val, 0]})
            thresh_rules = (
                alt.Chart(thresh_df)
                .mark_rule(color="#fbbf24", strokeDash=[4, 4], strokeWidth=1.5)
                .encode(y="y:Q")
            )
            break_pts = (
                alt.Chart(hist_df[hist_df["diff_break"]])
                .mark_point(color="#fbbf24", size=90, filled=True)
                .encode(x="time_ist:N", y=f"{net_col}:Q")
            )
            st.altair_chart(
                (net_bars + net_line + thresh_rules + break_pts).properties(
                    height=180,
                    title=f"Put vs Call ΔOI Difference & Breakout (Threshold ±{fmt_lakhs(thresh_val)})",
                ),
                use_container_width=True,
            )
        else:
            st.info("Waiting for intraday snapshots to build the Change in OI timeline...")

    with col2:
        st.subheader("📊 Strike-Wise Change in OI & Total OI Walls")
        strikes_df = pd.DataFrame([s.to_dict() for s in snap.strikes])
        if not strikes_df.empty:
            near_df = strikes_df[
                (strikes_df["strike"] >= snap.atm_strike - 8 * SYMBOLS[snap.symbol].strike_step)
                & (strikes_df["strike"] <= snap.atm_strike + 8 * SYMBOLS[snap.symbol].strike_step)
            ].copy()

            chg_melted = near_df.melt(
                id_vars=["strike"],
                value_vars=["pe_chg_oi", "ce_chg_oi"],
                var_name="Type",
                value_name="ChangeInOI",
            )
            chg_melted["Type"] = chg_melted["Type"].map({"pe_chg_oi": "PE ΔOI", "ce_chg_oi": "CE ΔOI"})

            strike_chg_chart = (
                alt.Chart(chg_melted)
                .mark_bar()
                .encode(
                    x=alt.X("strike:O", title="Strike Price"),
                    y=alt.Y("ChangeInOI:Q", title="Change in OI"),
                    xOffset="Type:N",
                    color=alt.Color(
                        "Type:N",
                        scale=alt.Scale(domain=["PE ΔOI", "CE ΔOI"], range=["#10b981", "#ef4444"]),
                        legend=alt.Legend(orient="top"),
                    ),
                    tooltip=["strike", "Type", alt.Tooltip("ChangeInOI:Q", format=",")],
                )
                .properties(height=280)
            )
            st.altair_chart(strike_chg_chart, use_container_width=True)

            # Spot vs VWAP chart
            vwap_df = pd.DataFrame(snap.vwap_series) if snap.vwap_series else pd.DataFrame(history_points)
            if not vwap_df.empty and "vwap" in vwap_df.columns:
                price_col = "close" if "close" in vwap_df.columns else "spot_price"
                vwap_melted = vwap_df.melt(
                    id_vars=["time_ist"],
                    value_vars=[price_col, "vwap"],
                    var_name="Series",
                    value_name="Price",
                )
                vwap_melted["Series"] = vwap_melted["Series"].map({price_col: "Spot Price", "vwap": "VWAP"})
                vwap_chart = (
                    alt.Chart(vwap_melted)
                    .mark_line(strokeWidth=2)
                    .encode(
                        x=alt.X("time_ist:N", title="Time (IST)"),
                        y=alt.Y("Price:Q", scale=alt.Scale(zero=False)),
                        color=alt.Color(
                            "Series:N",
                            scale=alt.Scale(domain=["Spot Price", "VWAP"], range=["#38bdf8", "#f59e0b"]),
                            legend=alt.Legend(orient="top"),
                        ),
                        tooltip=["time_ist", "Series", alt.Tooltip("Price:Q", format=",.2f")],
                    )
                    .properties(height=150, title="Rule 3: Spot Price vs Intraday VWAP")
                )
                st.altair_chart(vwap_chart, use_container_width=True)


def main() -> None:
    st.title("⚡ NIFTY 50 — Live Change in OI & 5-Rule Strategy Terminal")

    params_file = load_strategy_params_file()
    strategy_presets = params_file.get("strategies") or {}
    strategy_keys = list(strategy_presets.keys()) or ["sanjay_kathuria_5rule"]

    with st.sidebar:
        st.header("Strategy & Feed Settings")
        symbol = st.selectbox("Index Symbol", list(SYMBOLS.keys()), index=0)
        selected_strategy = st.selectbox(
            "Strategy Preset (strategy_params.json)",
            strategy_keys,
            format_func=lambda k: strategy_presets.get(k, {}).get("label", k),
            index=0,
        )
        if selected_strategy in strategy_presets:
            st.caption(strategy_presets[selected_strategy].get("description", ""))

        feed_mode = st.selectbox(
            "Data Source (Indian Market)",
            [
                "NSE Live (+Yahoo VWAP)",
                "SAS Online (Alpha Trade)",
                "Simulator (Bullish Crossover)",
                "Simulator (Bearish Breakdown)",
                "Simulator (OI Trap Whipsaw)",
            ],
            index=0,
        )
        profile_keys = list(SIMULATION_PROFILES.keys())
        selected_profile_id = st.selectbox(
            "Simulation Backtest Profile",
            profile_keys,
            format_func=lambda k: SIMULATION_PROFILES[k].name,
            index=0,
        )
        active_profile = SIMULATION_PROFILES[selected_profile_id]

        auto_refresh = st.checkbox("Auto-Refresh Live Feed", value=True)
        refresh_sec = st.slider("Refresh Interval (sec)", 5, 60, 15)

        st.divider()
        st.subheader("Live Strategy Parameters")
        p_cfg = load_strategy_config(strategy_name=selected_strategy)
        enforce_1130 = st.checkbox("Rule 1: Enforce Post-11:30 AM Filter", value=p_cfg.enforce_time_filter)
        bull_pcr = st.number_input("Rule 2: Bullish PCR >=", value=float(p_cfg.bullish_pcr_threshold), step=0.05)
        bear_pcr = st.number_input("Rule 2: Bearish PCR <=", value=float(p_cfg.bearish_pcr_threshold), step=0.05)
        vwap_band = st.slider("Rule 3: Near-VWAP Band (%)", 0.05, 0.75, float(p_cfg.vwap_band_pct), 0.05)
        target_pts = st.slider("Rule 4: Profit Target (pts)", 30, 40, int(p_cfg.target_points), 1)
        sl_pts = st.slider("Rule 5: Strict Stop Loss (pts)", 25, 30, int(p_cfg.stop_loss_points), 1)
        oi_diff_lakhs = st.slider(
            "OI Diff Breakout Threshold (Lakhs)",
            1.0,
            25.0,
            float(p_cfg.oi_diff_breakout_threshold) / 100_000.0,
            0.5,
        )
        require_diff_break = st.checkbox(
            "Require OI Diff Breakout for BUY Signal",
            value=p_cfg.require_oi_diff_breakout,
        )
        smc_ratio = st.slider(
            "SMC PE/CE Ratio Imbalance",
            1.1,
            3.5,
            float(p_cfg.smc_imbalance_ratio),
            0.1,
        )
        require_vwap_band = st.checkbox(
            "Require Tight Near-VWAP Pullback Band",
            value=p_cfg.require_near_vwap_band,
        )
        lot_size = st.number_input(
            "Lot Size",
            min_value=1,
            value=SYMBOLS[symbol].default_lot_size,
            step=5,
        )
        use_atm_scope = st.checkbox("Focus ΔOI Graph on ATM ±8 Strikes", value=True)

    cfg = StrategyConfig(
        enforce_time_filter=enforce_1130,
        bullish_pcr_threshold=bull_pcr,
        bearish_pcr_threshold=bear_pcr,
        bullish_chg_pcr_threshold=bull_pcr,
        bearish_chg_pcr_threshold=bear_pcr,
        vwap_band_pct=vwap_band,
        target_points=float(target_pts),
        stop_loss_points=float(sl_pts),
        oi_diff_breakout_threshold=int(oi_diff_lakhs * 100_000),
        smc_imbalance_ratio=float(smc_ratio),
        require_oi_diff_breakout=require_diff_break,
        require_near_vwap_band=require_vwap_band,
        lot_size=int(lot_size),
    )

    @st.fragment(run_every=f"{refresh_sec}s" if auto_refresh else None)
    def live_panel() -> None:
        snap, history_points = fetch_and_evaluate(symbol, feed_mode, cfg)
        render_flashing_banner(snap)
        render_flashing_kpis(snap)
        render_change_in_oi_charts(snap, history_points, use_atm_scope=use_atm_scope)

        st.subheader("🧭 AutoTrender Intraday Interval Sheet (PE vs CE ΔOI Difference Breakout)")
        if history_points:
            at_rows = []
            for p in reversed(history_points[-24:]):
                ce_d = p.get("atm_ce_chg_oi", 0) if use_atm_scope else p.get("total_ce_chg_oi", 0)
                pe_d = p.get("atm_pe_chg_oi", 0) if use_atm_scope else p.get("total_pe_chg_oi", 0)
                diff_d = p.get("atm_net_chg_oi", 0) if use_atm_scope else p.get("net_chg_oi", 0)
                at_rows.append(
                    {
                        "Time (IST)": p.get("time_ist", ""),
                        "Spot": p.get("spot_price", 0.0),
                        "VWAP": p.get("vwap", 0.0),
                        "CE ΔOI": fmt_lakhs(ce_d),
                        "PE ΔOI": fmt_lakhs(pe_d),
                        "Diff (PE - CE)": fmt_lakhs(diff_d),
                        "ΔOI PCR": p.get("pcr_chg_oi", 1.0),
                        "Breakout": p.get("oi_diff_breakout_status", "INSIDE_RANGE"),
                        "AutoTrender": p.get("autotrender_signal") or p.get("signal_action", "WAIT"),
                    }
                )
            st.dataframe(pd.DataFrame(at_rows), use_container_width=True, hide_index=True)

        c1, c2 = st.columns([1.0, 1.3])
        with c1:
            st.subheader("✅ 5 Proven Rules Checklist")
            rules_df = pd.DataFrame(
                [
                    {
                        "Rule": f"#{r.rule_number} {r.name}",
                        "Status": f"{'PASS' if r.passed else 'WAIT'} ({r.status_label})",
                        "Details": r.detail,
                    }
                    for r in snap.rules
                ]
            )
            st.dataframe(rules_df, use_container_width=True, hide_index=True)

        with c2:
            st.subheader("📋 ATM Option Chain & Buildup Snapshot")
            step_sz = SYMBOLS[snap.symbol].strike_step
            oc_rows = [
                {
                    "CE OI": s.ce_oi,
                    "CE ΔOI": s.ce_chg_oi,
                    "CE LTP": s.ce_ltp,
                    "STRIKE": int(s.strike),
                    "PE LTP": s.pe_ltp,
                    "PE ΔOI": s.pe_chg_oi,
                    "PE OI": s.pe_oi,
                }
                for s in snap.strikes
                if abs(s.strike - snap.atm_strike) <= 5 * step_sz
            ]
            st.dataframe(pd.DataFrame(oc_rows), use_container_width=True, hide_index=True)

    live_panel()

    with st.expander("🧪 Simulation Profile & Paper-Trading Backtest Report", expanded=True):
        sim_col1, sim_col2 = st.columns([1.0, 1.5])
        with sim_col1:
            sim_scenario = st.selectbox(
                "Replay Scenario",
                ["bullish_crossover", "bearish_breakdown", "oi_trap_whipsaw"],
                index=0,
            )
            report = run_profile_simulation(
                profile_id=selected_profile_id,
                symbol=symbol,
                scenario=sim_scenario,
            )
            m1, m2, m3 = st.columns(3)
            m1.metric("Simulated Net P&L", f"₹{report.net_pnl_inr:,.0f}", f"{report.return_pct:+.2f}%")
            m2.metric("Win Rate", f"{report.win_rate_pct:.1f}%", f"{report.wins}W / {report.losses}L")
            m3.metric("Total Trades", f"{report.total_trades}", f"{report.net_pnl_points:+.1f} pts")

            if report.trades:
                st.dataframe(
                    pd.DataFrame([t.to_dict() for t in report.trades])[
                        ["option_symbol", "entry_time", "entry_price", "exit_time", "exit_price", "status", "pnl_points", "pnl_inr"]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("No trades triggered in this scenario (capital protected by 5-Rule / OI Trap filters).")

        with sim_col2:
            eq_df = pd.DataFrame(report.equity_curve)
            if not eq_df.empty:
                eq_chart = (
                    alt.Chart(eq_df)
                    .mark_area(color="#10b981", opacity=0.25, line={"color": "#10b981", "strokeWidth": 2.5})
                    .encode(
                        x=alt.X("time_ist:N", title="Time (IST)"),
                        y=alt.Y("equity_inr:Q", scale=alt.Scale(zero=False), title="Simulated Equity (₹)"),
                        tooltip=["time_ist", alt.Tooltip("equity_inr:Q", format=",.2f"), "signal"],
                    )
                    .properties(height=250, title=f"Simulated Equity Curve — {report.profile_name}")
                )
                st.altair_chart(eq_chart, use_container_width=True)


if __name__ == "__main__":
    main()
