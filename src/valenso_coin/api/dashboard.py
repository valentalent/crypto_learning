"""Inline HTML mining dashboard for ValensoCoin."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

DASHBOARD_HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ValensoCoin Dashboard</title>
<style>
  *{margin:0;padding:0;box-sizing:border-box}
  body{
    font-family:'Segoe UI',system-ui,-apple-system,sans-serif;
    background:#0f1117;color:#e2e4e9;
    min-height:100vh;
  }
  header{
    background:linear-gradient(135deg,#1a1d2e 0%,#12141f 100%);
    border-bottom:1px solid #2a2d3a;
    padding:1rem 2rem;display:flex;align-items:center;gap:1rem;
  }
  header h1{font-size:1.4rem;font-weight:700;color:#f0f0f0}
  header .coin{color:#f7931a;font-weight:800}
  .container{max-width:1200px;margin:0 auto;padding:1.5rem}

  /* Stats cards */
  .stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1rem;margin-bottom:1.5rem}
  .card{
    background:#181b28;border:1px solid #2a2d3a;border-radius:10px;
    padding:1.2rem;transition:border-color .2s;
  }
  .card:hover{border-color:#3a3f52}
  .card .label{font-size:.75rem;text-transform:uppercase;letter-spacing:.05em;color:#7a7f8e;margin-bottom:.4rem}
  .card .value{font-size:1.5rem;font-weight:700;color:#f0f0f0;font-variant-numeric:tabular-nums}
  .card .value.balance{color:#4ade80}

  /* Mine button */
  .mine-section{margin-bottom:1.5rem;display:flex;align-items:center;gap:1rem}
  .mine-btn{
    background:linear-gradient(135deg,#f7931a,#e8820e);
    color:#fff;border:none;border-radius:8px;
    padding:.75rem 2rem;font-size:1rem;font-weight:600;
    cursor:pointer;transition:opacity .2s,transform .1s;
    display:flex;align-items:center;gap:.5rem;
  }
  .mine-btn:hover{opacity:.9}
  .mine-btn:active{transform:scale(.97)}
  .mine-btn:disabled{opacity:.5;cursor:not-allowed}
  .spinner{
    width:16px;height:16px;border:2px solid rgba(255,255,255,.3);
    border-top-color:#fff;border-radius:50%;
    animation:spin .6s linear infinite;display:none;
  }
  .mine-btn.mining .spinner{display:inline-block}
  @keyframes spin{to{transform:rotate(360deg)}}
  .mine-result{font-size:.85rem;color:#7a7f8e}
  .mine-result.ok{color:#4ade80}
  .mine-result.err{color:#f87171}

  /* Block explorer */
  .explorer h2{font-size:1.1rem;font-weight:600;margin-bottom:.75rem;color:#c0c4d0}
  table{width:100%;border-collapse:collapse}
  th{
    text-align:left;font-size:.7rem;text-transform:uppercase;letter-spacing:.05em;
    color:#7a7f8e;padding:.6rem .75rem;border-bottom:1px solid #2a2d3a;
  }
  td{
    padding:.65rem .75rem;border-bottom:1px solid #1e2130;
    font-size:.85rem;font-variant-numeric:tabular-nums;
  }
  tr:hover td{background:#1c1f2e}
  .hash{font-family:'SF Mono',Consolas,monospace;color:#60a5fa;font-size:.8rem}
  .mono{font-family:'SF Mono',Consolas,monospace}

  /* Slide-in animation for new blocks */
  @keyframes slideIn{
    from{opacity:0;transform:translateY(-8px)}
    to{opacity:1;transform:translateY(0)}
  }
  .new-row{animation:slideIn .3s ease-out}

  /* Responsive */
  @media(max-width:640px){
    .container{padding:1rem}
    .stats{grid-template-columns:1fr 1fr}
    .card .value{font-size:1.2rem}
    th:nth-child(4),td:nth-child(4),
    th:nth-child(5),td:nth-child(5){display:none}
  }
</style>
</head>
<body>

<header>
  <h1><span class="coin">&#x20BF;</span> Valenso<span class="coin">Coin</span></h1>
</header>

<div class="container">

  <div class="stats">
    <div class="card">
      <div class="label">Chain Height</div>
      <div class="value" id="height">-</div>
    </div>
    <div class="card">
      <div class="label">Difficulty</div>
      <div class="value" id="difficulty">-</div>
    </div>
    <div class="card">
      <div class="label">Total Work</div>
      <div class="value" id="work">-</div>
    </div>
    <div class="card">
      <div class="label">Mempool</div>
      <div class="value" id="mempool">-</div>
    </div>
    <div class="card">
      <div class="label">Miner Balance</div>
      <div class="value balance" id="balance">-</div>
    </div>
  </div>

  <div class="mine-section">
    <button class="mine-btn" id="mineBtn" onclick="mineBlock()">
      <div class="spinner"></div>
      <span>Mine Block</span>
    </button>
    <span class="mine-result" id="mineResult"></span>
  </div>

  <div class="explorer">
    <h2>Recent Blocks</h2>
    <table>
      <thead>
        <tr>
          <th>Height</th>
          <th>Hash</th>
          <th>Timestamp</th>
          <th>Txs</th>
          <th>Nonce</th>
        </tr>
      </thead>
      <tbody id="blockTable"></tbody>
    </table>
  </div>

</div>

<script>
const MINER_ADDRESS = "{{MINER_ADDRESS}}";
const COIN = 100000000;
let lastKnownHeight = -1;

function fmt(units) {
  const whole = Math.floor(units / COIN);
  const frac = units % COIN;
  return whole.toLocaleString() + "." + String(frac).padStart(8, "0") + " VC";
}

function shortHash(h) {
  return h ? h.slice(0, 10) + "\u2026" + h.slice(-6) : "-";
}

function fmtDifficulty(hexTarget) {
  if (!hexTarget) return "-";
  const leadingZeros = (hexTarget.replace("0x","").match(/^0*/)||[""])[0].length;
  return leadingZeros + " leading zeros";
}

function fmtWork(w) {
  if (w === undefined || w === null) return "-";
  if (w > 1e12) return (w / 1e12).toFixed(1) + "T";
  if (w > 1e9) return (w / 1e9).toFixed(1) + "G";
  if (w > 1e6) return (w / 1e6).toFixed(1) + "M";
  if (w > 1e3) return (w / 1e3).toFixed(1) + "K";
  return String(w);
}

function fmtTime(ts) {
  if (!ts) return "-";
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString() + " " + d.toLocaleDateString();
}

async function fetchStats() {
  try {
    const [info, pool, bal] = await Promise.all([
      fetch("/chain/info").then(r => r.json()),
      fetch("/mempool").then(r => r.json()),
      fetch("/address/" + MINER_ADDRESS + "/balance").then(r => r.json()),
    ]);
    document.getElementById("height").textContent = info.height;
    document.getElementById("difficulty").textContent = fmtDifficulty(info.difficulty_target);
    document.getElementById("work").textContent = fmtWork(info.total_work);
    document.getElementById("mempool").textContent = pool.size + " tx";
    document.getElementById("balance").textContent = fmt(bal.balance);
  } catch (e) { /* silent */ }
}

async function fetchBlocks() {
  try {
    const r = await fetch("/blocks?start=0&limit=20");
    const data = await r.json();
    const tbody = document.getElementById("blockTable");
    const blocks = data.blocks.slice().reverse();
    const newHeight = blocks.length > 0 ? blocks[0].header.height : -1;
    const heightChanged = newHeight !== lastKnownHeight;
    lastKnownHeight = newHeight;

    tbody.innerHTML = blocks.map((b, i) => {
      const cls = (heightChanged && i === 0) ? ' class="new-row"' : "";
      const h = b.header;
      return "<tr" + cls + ">"
        + "<td>" + h.height + "</td>"
        + '<td class="hash">' + shortHash(b.block_hash) + "</td>"
        + "<td>" + fmtTime(h.timestamp) + "</td>"
        + "<td>" + b.transactions.length + "</td>"
        + '<td class="mono">' + h.nonce + "</td>"
        + "</tr>";
    }).join("");
  } catch (e) { /* silent */ }
}

async function mineBlock() {
  const btn = document.getElementById("mineBtn");
  const result = document.getElementById("mineResult");
  btn.disabled = true;
  btn.classList.add("mining");
  result.textContent = "Mining\u2026";
  result.className = "mine-result";

  try {
    const r = await fetch("/mine", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({miner_address: MINER_ADDRESS}),
    });
    const data = await r.json();
    if (r.ok) {
      result.textContent = "Block " + data.height + " mined! Hash: " + (data.block_hash || "").slice(0, 16) + "\u2026";
      result.className = "mine-result ok";
      fetchStats();
      fetchBlocks();
    } else {
      result.textContent = "Error: " + (data.detail || "unknown");
      result.className = "mine-result err";
    }
  } catch (e) {
    result.textContent = "Network error";
    result.className = "mine-result err";
  } finally {
    btn.disabled = false;
    btn.classList.remove("mining");
  }
}

// Initial fetch
fetchStats();
fetchBlocks();

// Polling
setInterval(fetchStats, 2000);
setInterval(fetchBlocks, 5000);
</script>
</body>
</html>
"""


def setup_dashboard(app: FastAPI, miner_address: str) -> None:
    """Add the dashboard route to the FastAPI app."""
    html = DASHBOARD_HTML.replace("{{MINER_ADDRESS}}", miner_address)

    @app.get("/", response_class=HTMLResponse)
    def dashboard():
        return html
