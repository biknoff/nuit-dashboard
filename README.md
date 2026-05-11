# NUIT Dashboard

Prop firm account economics dashboard — runs entirely in your browser via
Pyodide. No backend, $0 recurring cost. Deployed at
[nuit.losveri.com](https://nuit.losveri.com).

## Architecture

```
index.html  ─→ loads Pyodide (Python in WASM) + Plotly.js
              ─→ fetches src/monte_carlo.py + data/accounts.json
              ─→ runs Monte-Carlo seat lifecycle simulator in the browser
              ─→ renders charts + tables
```

- **Compute:** Pyodide v0.26 + NumPy, ~456 LOC ported verbatim from the
  source Streamlit dashboard at `/Users/leo/cocktail_audit_repo/dashboard/`.
- **Charts:** Plotly.js (CDN, browser-native).
- **Hosting:** Cloudflare Pages free tier, custom domain `nuit.losveri.com`.

## Tabs

| Tab | Purpose |
|---|---|
| Compare | Side-by-side static table of all 4 account types |
| Simulator | Monte-Carlo lifecycle for one account, strategy sliders |
| Purdia 100K | Account spec + paths A/B/C |
| Growth 50K | Tradeify Growth spec |
| Select Flex 50K | Tradeify Select Flex spec |
| Select Daily 50K | Tradeify Select Daily spec |
| Portfolio | Greedy multi-account allocator under caps (5 Tradeify funded, 3 Purdia LFA) |

## Run locally

```bash
python3 -m http.server 8000
open http://localhost:8000
```

## Tests

```bash
python3 -m pytest tests/ -v
```

The 13 tests are a 1-to-1 port of the source dashboard's test suite (with
pandas / yaml dependencies dropped). The `parse_profile_yaml` test was
replaced with a simpler firm-field parity check since `Account Profiles/`
markdown is not bundled into this static site.

## Performance

4 accounts × 10,000 paths × 252 days completes in ~1.1s native Python.
Pyodide overhead pushes this to roughly 5-10s in-browser depending on
hardware. If sliders make this feel sluggish, drop default `n_paths` to
5,000 in the Simulator tab.

A Web Worker port is a Phase 3 ask. Current single-threaded execution
keeps complexity low and is fast enough on a modern laptop.

## Account specs

`data/accounts.json` is the canonical source for the simulator. It was
converted from the YAMLs at
`cocktail_audit_repo/dashboard/account_specs/*.yaml` (operator-corrected).

## Deploy

Cloudflare Pages builds on every push to `main`. Build command empty,
output directory `/`. SSL + custom-domain config done via CF API at
project setup; no per-deploy steps.

## Phase 3 backlog

- Web Worker for non-blocking Monte-Carlo (currently UI freezes ~5-10s during a run).
- CSV upload of real daily P&L (currently parametric only).
- True MIP solver for portfolio optimization (currently greedy by ROI).
- Bundle / mirror `Account Profiles/*.md` to per-account tabs.
- Save / share parameter sets via URL hash.
