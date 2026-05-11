// UI bridge — Pyodide load, tab routing, simulation dispatch, rendering.
import { histogram } from "./plots.js";

let pyodide = null;
let accounts = null;
const statusEl = document.getElementById("pyodide-status");

async function bootPyodide() {
  statusEl.textContent = "loading Python runtime...";
  pyodide = await loadPyodide();
  statusEl.textContent = "loading NumPy...";
  await pyodide.loadPackage(["numpy"]);
  statusEl.textContent = "loading simulator...";
  const code = await (await fetch("src/monte_carlo.py")).text();
  pyodide.FS.mkdirTree("/app");
  pyodide.FS.writeFile("/app/monte_carlo.py", code);
  pyodide.runPython(`
import sys
sys.path.insert(0, "/app")
import monte_carlo as mc
  `);
  const j = await (await fetch("data/accounts.json")).text();
  accounts = JSON.parse(j);
  pyodide.globals.set("ACCOUNTS_JSON", j);
  pyodide.runPython("import json; ACCOUNTS = json.loads(ACCOUNTS_JSON)");
  statusEl.textContent = "ready";
  statusEl.style.color = "var(--good)";
  renderCompare();
  renderAccountInfo();
}

// ---------------- Tabs ----------------
document.querySelectorAll("nav.tabs button").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("nav.tabs button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const t = btn.dataset.tab;
    document.querySelectorAll("section[data-panel]").forEach((s) => {
      s.classList.toggle("active", s.dataset.panel === t);
    });
  });
});

// ---------------- Slider outputs ----------------
function wireSlider(id) {
  const i = document.getElementById(id);
  const o = document.getElementById(id + "-out");
  if (!i || !o) return;
  const upd = () => { o.textContent = i.value; };
  i.addEventListener("input", upd);
  upd();
}
["s-mean","s-std","s-active","s-sizing","s-skew",
 "p-mean","p-std","p-active","p-sizing"].forEach(wireSlider);

// ---------------- Compare ----------------
function renderCompare() {
  const rows = [];
  for (const [key, s] of Object.entries(accounts)) {
    if (key === "purdia_100k") {
      const sfa = s.sfa, lfa = s.lfa;
      rows.push({
        Account: s.display_name,
        "Seat cost": `$${s.seat_cost}`,
        "Activation fee": `$${s.activation_fee} (B/C only)`,
        Split: `${Math.round(s.profit_split_trader*100)}/${Math.round(s.profit_split_firm*100)}`,
        "Eval rule": `SFA: hit $${sfa.profit_target}, ${sfa.min_trading_days} days, ${sfa.min_profitable_days} green, $${sfa.drawdown_amount} EOD trail`,
        "Funded rule": `Temp SFA: $0 static floor, $10K LFA cap`,
        "DD lock": "Temp SFA $0 / LFA $100",
        "Payout cadence": "Daily (Temp SFA + LFA)",
        "Max payout/cycle": "A: $2,700 gross | B/C: variable",
        "Min days": `${sfa.min_trading_days}`,
        Consistency: "None",
        "Multi-acct cap": `${lfa.max_live_brokerage_accounts} LFA max`,
      });
      continue;
    }
    const ev = s.evaluation, fn = s.funded, pay = s.payout;
    rows.push({
      Account: s.display_name,
      "Seat cost": `$${s.seat_cost}`,
      "Activation fee": `$${s.activation_fee}`,
      Split: `${Math.round(s.profit_split_trader*100)}/${Math.round(s.profit_split_firm*100)}`,
      "Eval rule": `Hit $${ev.pass_balance}, min ${ev.min_trading_days}d, DLL ${ev.daily_loss_limit || "None"}, trail $${ev.trailing_drawdown_amount}`,
      "Funded rule": `DLL ${fn.daily_loss_limit || "None"}, lock $${fn.drawdown_lock_trigger_balance} → floor $${fn.locked_drawdown_floor}`,
      "DD lock": `$${fn.locked_drawdown_floor} permanent after $${fn.drawdown_lock_trigger_balance} EOD`,
      "Payout cadence": pay.frequency || "tiered",
      "Max payout/cycle": maxPayoutStr(pay),
      "Min days": `Eval: ${ev.min_trading_days}`,
      Consistency: `Eval: ${ev.consistency_rule_pct || "None"} / Funded: ${fn.consistency_rule_pct || "None"}`,
      "Multi-acct cap": `Max ${s.multi_account.max_total_funded} funded, eval unlimited`,
    });
  }
  // Transpose: rows are attribute, columns are accounts.
  const attrs = Object.keys(rows[0]).filter((k) => k !== "Account");
  let html = "<table><thead><tr><th></th>";
  rows.forEach((r) => { html += `<th>${r.Account}</th>`; });
  html += "</tr></thead><tbody>";
  attrs.forEach((a) => {
    html += `<tr><th>${a}</th>`;
    rows.forEach((r) => { html += `<td>${r[a]}</td>`; });
    html += "</tr>";
  });
  html += "</tbody></table>";
  document.getElementById("compare-table").innerHTML = html;
}
function maxPayoutStr(pay) {
  if (pay.payout_tiers_gross) {
    const t = pay.payout_tiers_gross;
    return `Tiered: ${t["1"]}/${t["2"]}/${t["3"]}/${t["4"]}`;
  }
  if (pay.payout_cap) return `$${pay.payout_cap} cap`;
  return "-";
}

// ---------------- Per-account info ----------------
function renderAccountInfo() {
  for (const [key, s] of Object.entries(accounts)) {
    const el = document.getElementById(`info-${key}`);
    if (!el) continue;
    el.innerHTML = renderSpec(key, s);
  }
}
function renderSpec(key, s) {
  let html = `<h2>${s.display_name}</h2>`;
  html += `<div class="info-block">
    <div class="kv">
      <span class="k">Firm</span><span class="v">${s.firm}</span>
      <span class="k">Account size</span><span class="v">$${(s.account_size||0).toLocaleString()}</span>
      <span class="k">Seat cost</span><span class="v">$${s.seat_cost}</span>
      <span class="k">Activation fee</span><span class="v">$${s.activation_fee}</span>
      <span class="k">Profit split (trader)</span><span class="v">${Math.round(s.profit_split_trader*100)}%</span>
    </div></div>`;
  if (key === "purdia_100k") {
    const p = s.paths;
    html += `<div class="info-block"><h3>Paths</h3>`;
    for (const [k, v] of Object.entries(p)) {
      html += `<div class="kv">
        <span class="k">Path ${k} — ${v.name}</span><span class="v">${v.description}</span>
      </div>`;
    }
    html += `</div>`;
  } else {
    html += `<div class="info-block"><h3>Evaluation</h3>
      <pre>${JSON.stringify(s.evaluation, null, 2)}</pre></div>`;
    html += `<div class="info-block"><h3>Funded</h3>
      <pre>${JSON.stringify(s.funded, null, 2)}</pre></div>`;
    html += `<div class="info-block"><h3>Payout</h3>
      <pre>${JSON.stringify(s.payout, null, 2)}</pre></div>`;
  }
  if (s.strategy_fit) {
    html += `<div class="info-block"><h3>Strategy fit</h3>
      <p><strong>Best for:</strong></p><ul>`;
    s.strategy_fit.best.forEach((b) => { html += `<li>${b}</li>`; });
    html += `</ul><p><strong>Worst for:</strong></p><ul>`;
    s.strategy_fit.worst.forEach((b) => { html += `<li>${b}</li>`; });
    html += `</ul></div>`;
  }
  return html;
}

// ---------------- Simulation runner ----------------
function metricCard(label, value, klass = "") {
  return `<div class="card"><div class="label">${label}</div><div class="value ${klass}">${value}</div></div>`;
}

function runSim() {
  if (!pyodide) return;
  const mean = +document.getElementById("s-mean").value;
  const std = +document.getElementById("s-std").value;
  const active = +document.getElementById("s-active").value / 100;
  const sizing = +document.getElementById("s-sizing").value;
  const skew = +document.getElementById("s-skew").value;
  const nPaths = +document.getElementById("s-paths").value;
  const horizon = +document.getElementById("s-horizon").value;
  const seed = +document.getElementById("s-seed").value;
  const [key, path] = document.getElementById("s-account").value.split("|");

  const status = document.getElementById("run-status");
  const btn = document.getElementById("run-sim");
  btn.disabled = true;
  status.textContent = `running ${nPaths} paths...`;
  const t0 = performance.now();

  // Defer so the UI repaints first.
  setTimeout(() => {
    try {
      pyodide.globals.set("ARGS", pyodide.toPy({
        key, path: path || "A", mean, std, active, sizing, skew,
        n_paths: nPaths, horizon, seed,
      }));
      pyodide.runPython(`
spec = ACCOUNTS[ARGS["key"]]
strat = mc.StrategyParams(
    mean=ARGS["mean"], std=ARGS["std"],
    active_rate=ARGS["active"], sizing_scale=ARGS["sizing"], skew=ARGS["skew"])
rows = mc.simulate_account(spec, strat,
    n_paths=int(ARGS["n_paths"]), horizon=int(ARGS["horizon"]),
    seed=int(ARGS["seed"]), purdia_path=ARGS["path"])
act_fee = 0.0
if ARGS["key"] == "purdia_100k":
    act_fee = spec["paths"][ARGS["path"]].get("activation_fee", 0)
metrics = mc.aggregate(rows, seat_cost=spec["seat_cost"], activation_fee=act_fee)
first_cash = [r["days_to_first_cash"] for r in rows
              if r["reached_first_payout"] and r["days_to_first_cash"] is not None]
withdrawn = [r["total_net_withdrawn"] for r in rows]
RESULT = {"metrics": metrics, "first_cash": first_cash, "withdrawn": withdrawn}
      `);
      const result = pyodide.globals.get("RESULT").toJs({ dict_converter: Object.fromEntries });
      renderSimResult(result);
      const ms = (performance.now() - t0).toFixed(0);
      status.textContent = `done in ${ms} ms`;
    } catch (err) {
      status.textContent = "error: " + err.message;
      console.error(err);
    } finally {
      btn.disabled = false;
    }
  }, 30);
}

function renderSimResult(r) {
  const m = r.metrics;
  const fmt$ = (v) => "$" + Math.round(v).toLocaleString();
  const fmtPct = (v) => (v.toFixed(1) + "%");
  const ev = m.EV_per_seat;
  const evKlass = ev > 0 ? "good" : "bad";
  const html = [
    metricCard("P(pass eval/SFA)", fmtPct(m.p_pass_eval_pct)),
    metricCard("P(first payout)", fmtPct(m.p_first_payout_pct)),
    metricCard("P(blow account)", fmtPct(m.p_blow_account_pct)),
    metricCard("E[days to first cash]", isNaN(m.E_days_to_first_cash) ? "—" : m.E_days_to_first_cash.toFixed(1)),
    metricCard("E[$ net withdrawn]", fmt$(m.E_net_withdrawn_per_seat)),
    metricCard("Avg days lived", m.avg_days_lived.toFixed(0)),
    metricCard("EV / seat", fmt$(ev), evKlass),
    metricCard("ROI", fmtPct(m.ROI_pct), evKlass),
    metricCard("Cycles / year", isNaN(m.cycles_per_year) ? "—" : m.cycles_per_year.toFixed(1)),
  ].join("");
  document.getElementById("sim-metrics").innerHTML = html;
  if (r.first_cash && r.first_cash.length) {
    histogram("sim-chart-firstcash", r.first_cash, "Trading days to first cash");
  } else {
    document.getElementById("sim-chart-firstcash").innerHTML =
      `<p class="caption" style="padding:24px">No paths reached first payout under current settings.</p>`;
  }
  histogram("sim-chart-withdrawn", r.withdrawn, "Net $ withdrawn per seat");
}

document.getElementById("run-sim").addEventListener("click", runSim);

// ---------------- Portfolio ----------------
const SEAT_TYPES = [
  ["Purdia 100K — Path A", "purdia_100k", "A"],
  ["Purdia 100K — Path B", "purdia_100k", "B"],
  ["Purdia 100K — Path C", "purdia_100k", "C"],
  ["Tradeify Growth 50K", "tradeify_growth", null],
  ["Tradeify Select Flex 50K", "tradeify_select_flex", null],
  ["Tradeify Select Daily 50K", "tradeify_select_daily", null],
];

function runPortfolio() {
  if (!pyodide) return;
  const cap = +document.getElementById("p-cap").value;
  const paths = +document.getElementById("p-paths").value;
  const horizon = +document.getElementById("p-horizon").value;
  const seed = +document.getElementById("p-seed").value;
  const mean = +document.getElementById("p-mean").value;
  const std = +document.getElementById("p-std").value;
  const active = +document.getElementById("p-active").value / 100;
  const sizing = +document.getElementById("p-sizing").value;

  const status = document.getElementById("port-status");
  const btn = document.getElementById("run-port");
  btn.disabled = true;
  status.textContent = "sampling per-seat EV...";

  setTimeout(() => {
    try {
      pyodide.globals.set("SEATS", pyodide.toPy(SEAT_TYPES));
      pyodide.globals.set("PARGS", pyodide.toPy({
        paths, horizon, seed, mean, std, active, sizing,
      }));
      pyodide.runPython(`
strat = mc.StrategyParams(
    mean=PARGS["mean"], std=PARGS["std"],
    active_rate=PARGS["active"], sizing_scale=PARGS["sizing"])
rows = []
for label, key, ppath in SEATS:
    spec = ACCOUNTS[key]
    df = mc.simulate_account(spec, strat,
        n_paths=int(PARGS["paths"]), horizon=int(PARGS["horizon"]),
        seed=int(PARGS["seed"]), purdia_path=ppath or "A")
    act_fee = 0.0
    if key == "purdia_100k":
        act_fee = spec["paths"][ppath].get("activation_fee", 0)
    agg = mc.aggregate(df, seat_cost=spec["seat_cost"], activation_fee=act_fee)
    rows.append({
        "Seat": label, "Cost": spec["seat_cost"] + act_fee,
        "EV": round(agg["EV_per_seat"], 2),
        "ROI": round(agg["ROI_pct"], 1),
        "avg_days_lived": round(agg["avg_days_lived"], 1),
        "cycles_yr": round(agg["cycles_per_year"], 2),
        "key": key, "path": ppath or "",
    })
PORT = rows
      `);
      const rows = pyodide.globals.get("PORT").toJs({ dict_converter: Object.fromEntries });
      renderPortfolio(rows, cap);
      status.textContent = "done";
    } catch (err) {
      status.textContent = "error: " + err.message;
      console.error(err);
    } finally {
      btn.disabled = false;
    }
  }, 30);
}

function renderPortfolio(rows, capital) {
  let html = `<table><thead><tr><th>Seat</th><th class="num">Cost</th>
    <th class="num">EV/seat</th><th class="num">ROI%</th>
    <th class="num">Avg days</th><th class="num">Cycles/yr</th></tr></thead><tbody>`;
  rows.forEach((r) => {
    html += `<tr><td>${r.Seat}</td><td class="num">$${r.Cost}</td>
      <td class="num">$${r.EV.toFixed(0)}</td><td class="num">${r.ROI.toFixed(1)}</td>
      <td class="num">${r.avg_days_lived}</td><td class="num">${r.cycles_yr}</td></tr>`;
  });
  html += "</tbody></table>";
  document.getElementById("port-perseat").innerHTML = html;

  // Greedy allocator
  const sorted = [...rows].sort((a, b) => b.ROI - a.ROI);
  let remaining = capital;
  let trade = 0, purdiaLfa = 0;
  const alloc = {};
  let progress = true;
  while (progress && remaining > 0) {
    progress = false;
    for (const s of sorted) {
      if (s.Cost > remaining) continue;
      if (s.EV <= 0) continue;
      if (s.key.startsWith("tradeify")) {
        if (trade >= 5) continue;
        trade++;
      } else if (s.key === "purdia_100k" && (s.path === "B" || s.path === "C")) {
        if (purdiaLfa >= 3) continue;
        purdiaLfa++;
      }
      alloc[s.Seat] = (alloc[s.Seat] || 0) + 1;
      remaining -= s.Cost;
      progress = true;
      break;
    }
  }

  if (Object.keys(alloc).length === 0) {
    document.getElementById("port-alloc").innerHTML =
      `<p class="caption">No positive-EV seat is affordable with this capital. Increase capital or revise strategy.</p>`;
    document.getElementById("port-metrics").innerHTML = "";
    return;
  }

  let aHtml = `<table><thead><tr><th>Seat</th><th class="num">Count</th>
    <th class="num">Total cost</th><th class="num">Total EV</th><th class="num">Avg days</th></tr></thead><tbody>`;
  let totalEv = 0, totalCost = 0, monthly = 0;
  for (const [name, count] of Object.entries(alloc)) {
    const row = rows.find((r) => r.Seat === name);
    const ev = row.EV * count, cost = row.Cost * count;
    totalEv += ev; totalCost += cost;
    if (row.avg_days_lived > 0) {
      monthly += (row.EV / (row.avg_days_lived / 21)) * count;
    }
    aHtml += `<tr><td>${name}</td><td class="num">${count}</td>
      <td class="num">$${cost.toLocaleString()}</td>
      <td class="num">$${ev.toFixed(0)}</td>
      <td class="num">${row.avg_days_lived}</td></tr>`;
  }
  aHtml += "</tbody></table>";
  document.getElementById("port-alloc").innerHTML = aHtml;

  const cards = [
    metricCard("Portfolio cost", "$" + totalCost.toLocaleString()),
    metricCard("Portfolio EV", "$" + totalEv.toFixed(0), totalEv > 0 ? "good" : "bad"),
    metricCard("Capital unused", "$" + remaining.toLocaleString()),
    metricCard("Est. monthly cash", "$" + monthly.toFixed(0)),
  ];
  if (monthly > 0) {
    cards.push(metricCard("Time to recover cost (mo)", (totalCost / monthly).toFixed(1)));
  }
  document.getElementById("port-metrics").innerHTML = cards.join("");
}

document.getElementById("run-port").addEventListener("click", runPortfolio);

// ---------------- Boot ----------------
bootPyodide().catch((err) => {
  statusEl.textContent = "boot failed: " + err.message;
  statusEl.style.color = "var(--bad)";
  console.error(err);
});
