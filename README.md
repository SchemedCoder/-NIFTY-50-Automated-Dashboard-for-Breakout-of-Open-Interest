# NIFTY-50-Automated-Dashboard-for-Breakout-of-Open-Interest

An automated **NIFTY 50 Intraday Options Trading Dashboard & GitHub Actions Workflow** built for **NSE India** and **SAS Online (`alpha.sasonline.in` / Stocko)**.

Tracks **Put vs. Call Change in Open Interest ($\Delta$OI) Accumulation**, flashes when the **Difference (`PE ΔOI - CE ΔOI`) breaks out**, and evaluates all parameters from [strategy_params.json](strategy_params.json).

Run it **locally in real time** (5–15 second auto-refresh with flashing parameter alerts) OR **in the cloud via GitHub Actions + GitHub Pages**.

---

## Strategy Presets & Parameters (`strategy_params.json`)

Edit `strategy_params.json` or select a preset in the Streamlit sidebar / GitHub Actions workflow inputs (`strategy`):

| Preset Key | Focus | Key Parameters |
| :--- | :--- | :--- |
| `smc_nitin_murarka_oi_breakout` | **SMC Nitin Murarka (Default)** | Two-sided `(PE ΔOI - CE ΔOI)` `±5.0L` breakout + `1.5x` imbalance, CE short-covering / PE unwinding, directional VWAP |
| `smc_aggressive_3x_ratio` | **SMC AutoTrender Strong Trend** | `>= 3.0x` PE/CE imbalance + `±10.0L` breakout, Target +40, SL -30 |
| `sanjay_kathuria_5rule` | **5 Proven Rules (Post-11:30)** | Post-11:30 AM filter, PCR ≥ 1.15 / ≤ 0.85, strict VWAP ±0.25% pullback, Target +35, SL -25 |

> **Important Note — GitHub Actions vs. Streamlit:**
> - **GitHub Actions (`live_oi_tracker.yml`)** updates `docs/data/*.json` and deploys the **live web dashboard on GitHub Pages** (`https://schemedcoder.github.io/-NIFTY-50-Automated-Dashboard-for-Breakout-of-Open-Interest/`). GitHub Actions cannot open a Streamlit browser window.
> - To launch **Streamlit**, run `streamlit run app.py` locally (or deploy `app.py` on [Streamlit Community Cloud](https://share.streamlit.io)).

---

## Strategy Rules Implemented (`src/strategy.py`)

| Rule | Logic | Dashboard Signal |
| :--- | :--- | :--- |
| **1. Post-11:30 AM Trend Confirmation** | Filters out morning opening volatility (`09:15–11:30 IST`). | Vertical gold line on the Intraday Change in OI graph + `ACTIVE_TRADING_WINDOW` status. |
| **2. PCR & Change in OI (ΔOI) Sentiment** | Tracks Overall PCR, ATM ΔOI PCR (`PE ΔOI / CE ΔOI`), Net ΔOI (`PE ΔOI - CE ΔOI`), 4-quadrant buildup, and OI Traps. | Flashing green/red KPI cards + live **Change in OI Over Time** & **Strike-Wise ΔOI** charts. |
| **3. Near-VWAP Entry Zone** | Computes intraday VWAP from 5-min bars and checks Spot proximity (`±0.25%` default) aligned with OI bias. | Spot vs VWAP chart + `IN ZONE` / `EXTENDED` badge. |
| **4. Defined Profit Target** | `+30` to `+40` points per lot (default `+35` pts) on ATM CE/PE option premium. | Exact Target ₹ price & ₹ reward per lot on the flashing entry banner. |
| **5. Strict Stop Loss** | `-25` to `-30` points per lot (default `-25` pts) on ATM CE/PE option premium. | Exact Stop Loss ₹ price, max ₹ risk per lot & Risk:Reward ratio. |

---

## 1. Run Locally in Real Time (Recommended for Sub-Minute Live Trading)

### Prerequisites
- Python 3.11+
- Install dependencies:
  ```bash
  pip install -r requirements.txt
  ```

### Launch the Live Flashing Streamlit Dashboard
```bash
streamlit run app.py
```
- Uses **NSE Live Option Chain + Yahoo Finance Intraday VWAP** by default (with automatic Simulator fallback when markets are closed or NSE blocks requests).
- Auto-refreshes every **5–60 seconds** (configurable in the sidebar).
- Includes **Simulator (Bullish Crossover / Bearish Breakdown)** modes so you can watch the Change in Open Interest curve evolve tick-by-tick anytime.

### Optional: Run Headless Local Collector Loop
```bash
python -m src.collector --symbols NIFTY BANKNIFTY --mode auto --loop --interval 15
```

---

## 2. One-Command GitHub Push (`NIFTY-50-Automated-Dashboard-for-Breakout-of-Open-Interest`) & Workflow Setup

1. Create an empty repository named **`NIFTY-50-Automated-Dashboard-for-Breakout-of-Open-Interest`** under your GitHub account (or export a `GITHUB_TOKEN` with `repo` scope so the script creates it automatically).
2. Run from the repo root:
   ```powershell
   .\scripts\push_to_github.ps1 -GitHubUser SchemedCoder -RepoName NIFTY-50-Automated-Dashboard-for-Breakout-of-Open-Interest
   ```
3. **Enable GitHub Pages**:
   - Go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**.
3. **Enable Workflow Write Permissions**:
   - Go to **Settings → Actions → General → Workflow permissions** and select **Read and write permissions**.
4. **(Recommended for Live Indian Market Cloud Data) Add SAS Online or NSE Config**:
   - Supports **SAS Online (Alpha Trade / Stocko)** (`alpha.sasonline.in`) and **NSE India** (`nseindia.com`).
   - Add your SAS Online credentials under **Settings → Secrets and variables → Actions**:
     - `SAS_ACCESS_TOKEN` (Bearer token from Alpha Trade / Stocko OAuth2), **or**
     - `SAS_USER_ID`, `SAS_PASSWORD`, `SAS_TOTP_SECRET` (if using `alphatrade` SDK)
     - Optional: `SAS_API_BASE_URL` (defaults to `https://alpha.sasonline.in`)
   - When set, `src/collector.py --mode auto` automatically uses `SASFetcher`; otherwise it queries `NSEFetcher` directly.
5. **Run or Wait for Schedule**:
   - `.github/workflows/live_oi_tracker.yml` runs automatically every 5 minutes during NSE market hours (`09:15–15:30 IST`, Mon–Fri) and updates `docs/data/`.
   - `.github/workflows/deploy_pages.yml` automatically deploys the updated dashboard to `https://<your-username>.github.io/<repo-name>/`.
   - You can also trigger **Live Intraday OI & Strategy Tracker** manually via **Actions → Run workflow** (including `seed_demo: true` to populate a sample intraday curve).

---

## Project Structure

- `app.py` — Local real-time Streamlit dashboard with flashing KPI cards & Altair Change in OI charts.
- `src/strategy.py` — 5 Proven Rules evaluator, Max Pain, 4-quadrant buildup, and OI Trap detector.
- `src/fetchers/` — `NSEFetcher`, `DhanFetcher`, and `SimulatorFetcher`.
- `src/collector.py` — CLI collector for GitHub Actions & continuous local loops.
- `docs/` — Static real-time HTML/Chart.js dashboard deployed by GitHub Pages.
- `tests/` — Unit and integration test suite (`pytest`).
