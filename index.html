<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0" />
  <title>台股籌碼氣象儀</title>
  <style>
    :root {
      --bg: #0b1120; --card: #131c31; --card-sub: #19243e; --border: #243252;
      --text: #f1f5f9; --muted: #94a3b8;
      --green: #10b981; --yellow: #f59e0b; --red: #ef4444; --blue: #38bdf8;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Noto Sans TC", sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.5;
      padding: 16px; max-width: 1024px; margin: 0 auto;
    }
    header {
      display: flex; justify-content: space-between; align-items: center;
      margin-bottom: 14px; flex-wrap: wrap; gap: 8px;
    }
    h1 { font-size: 1.25rem; font-weight: 700; letter-spacing: 0.5px; }
    .meta { font-size: 0.8rem; color: var(--muted); }
    .hero {
      background: linear-gradient(145deg, #16223d, #0f172a);
      border: 1px solid var(--border); border-radius: 16px;
      padding: 18px; margin-bottom: 14px;
    }
    .hero-top { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
    .badge {
      display: inline-flex; align-items: center; gap: 6px;
      font-size: 1.15rem; font-weight: 800; padding: 6px 14px;
      border-radius: 999px; background: rgba(255,255,255,0.08);
    }
    .hero-title { font-size: 1.05rem; font-weight: 700; margin-top: 10px; }
    .hero-desc { font-size: 0.88rem; color: var(--muted); margin-top: 4px; }
    .gauges {
      display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 16px;
    }
    .gauge-box {
      background: rgba(11, 17, 32, 0.65); border: 1px solid var(--border);
      border-radius: 12px; padding: 12px;
    }
    .gauge-label { font-size: 0.78rem; color: var(--muted); display: flex; justify-content: space-between; }
    .gauge-val { font-size: 1.5rem; font-weight: 800; margin: 4px 0 6px; }
    .bar-bg { height: 8px; border-radius: 99px; background: #1e293b; overflow: hidden; }
    .bar-fill { height: 100%; border-radius: 99px; transition: width 0.5s ease; }
    .alerts {
      background: rgba(239, 68, 68, 0.14); border: 1px solid rgba(239, 68, 68, 0.45);
      color: #fecaca; border-radius: 12px; padding: 12px 14px;
      margin-bottom: 14px; font-size: 0.86rem; display: none;
    }
    .alerts.show { display: block; }
    .alerts div + div { margin-top: 4px; }
    .grid {
      display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px;
    }
    @media (max-width: 720px) { .grid { grid-template-columns: 1fr; } }
    .dim-card {
      background: var(--card); border: 1px solid var(--border);
      border-radius: 14px; padding: 14px;
    }
    .dim-head {
      display: flex; justify-content: space-between; align-items: center;
      padding-bottom: 10px; margin-bottom: 8px; border-bottom: 1px solid var(--border);
    }
    .dim-title { font-size: 0.95rem; font-weight: 700; }
    .dim-weight { font-size: 0.75rem; color: var(--muted); background: var(--card-sub); padding: 2px 8px; border-radius: 6px; }
    .item {
      padding: 10px; border-radius: 10px; background: var(--card-sub);
      margin-bottom: 8px; cursor: pointer; border: 1px solid transparent;
    }
    .item:last-child { margin-bottom: 0; }
    .item:hover { border-color: #3b4f7a; }
    .item-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
    .item-name { font-size: 0.88rem; font-weight: 600; display: flex; align-items: center; gap: 7px; }
    .dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
    .dot.green { background: var(--green); box-shadow: 0 0 8px var(--green); }
    .dot.yellow { background: var(--yellow); box-shadow: 0 0 8px var(--yellow); }
    .dot.red { background: var(--red); box-shadow: 0 0 8px var(--red); }
    .item-right { text-align: right; }
    .item-val { font-size: 0.96rem; font-weight: 700; }
    .item-delta { font-size: 0.73rem; color: var(--muted); }
    .detail {
      display: none; margin-top: 10px; padding-top: 10px;
      border-top: 1px dashed var(--border); font-size: 0.8rem; color: var(--muted);
    }
    .item.open .detail { display: block; }
    .detail-head { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
    .spark { width: 100%; height: 52px; margin: 8px 0 4px; display: block; }
    .footer-tip { text-align: center; font-size: 0.75rem; color: var(--muted); margin-top: 16px; }
  </style>
</head>
<body>
  <header>
    <h1>台股籌碼氣象儀</h1>
    <div class="meta" id="meta">資料載入中...</div>
  </header>

  <section class="hero" id="hero">
    <div class="hero-top">
      <div class="badge" id="status-badge">⏳ 讀取中</div>
      <div class="meta" id="chart-hint">點擊任一指標可展開 60 日走勢</div>
    </div>
    <div class="hero-title" id="status-title">正在同步最新籌碼數據...</div>
    <div class="hero-desc" id="status-summary"></div>

    <div class="gauges">
      <div class="gauge-box">
        <div class="gauge-label"><span>多空動能（方向）</span><span>0空 ↔ 100多</span></div>
        <div class="gauge-val" id="bull-val">--</div>
        <div class="bar-bg"><div class="bar-fill" id="bull-bar" style="width:50%;background:var(--green)"></div></div>
      </div>
      <div class="gauge-box">
        <div class="gauge-label"><span>市場溫度（位階）</span><span>0冰點 ↔ 100過熱</span></div>
        <div class="gauge-val" id="temp-val">--</div>
        <div class="bar-bg"><div class="bar-fill" id="temp-bar" style="width:50%;background:var(--yellow)"></div></div>
      </div>
    </div>
  </section>

  <div class="alerts" id="alerts"></div>
  <main class="grid" id="grid"></main>
  <div class="footer-tip">每個交易日 22:30 自動更新證交所與期交所公開數據</div>

  <script>
    function buildSparkline(arr) {
      if (!arr || arr.length < 2) return "";
      const min = Math.min(...arr), max = Math.max(...arr);
      const span = (max - min) || 1;
      const pts = arr.map((v, i) => {
        const x = (i / (arr.length - 1)) * 300;
        const y = 46 - ((v - min) / span) * 40;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      }).join(" ");
      return `<svg class="spark" viewBox="0 0 300 52" preserveAspectRatio="none">
        <polyline fill="none" stroke="#38bdf8" stroke-width="2" points="${pts}" />
      </svg>`;
    }

    async function init() {
      try {
        const res = await fetch(`./data.json?t=${Date.now()}`);
        if (!res.ok) throw new Error("尚未產生 data.json");
        const d = await res.json();

        document.getElementById("meta").textContent = `資料日期：${d.trade_date}（更新：${d.updated_at}）`;
        document.getElementById("status-badge").textContent = d.status.badge;
        document.getElementById("status-title").textContent = d.status.title;
        document.getElementById("status-summary").textContent = d.status.summary;

        document.getElementById("bull-val").textContent = `${d.bull_score} 分`;
        const bullBar = document.getElementById("bull-bar");
        bullBar.style.width = `${d.bull_score}%`;
        bullBar.style.background = d.bull_score >= 52 ? "var(--green)" : "var(--red)";

        document.getElementById("temp-val").textContent = `${d.temp_score}°`;
        const tempBar = document.getElementById("temp-bar");
        tempBar.style.width = `${d.temp_score}%`;
        tempBar.style.background = d.temp_score >= 72 ? "var(--red)" : (d.temp_score <= 28 ? "var(--blue)" : "var(--yellow)");

        const alertBox = document.getElementById("alerts");
        if (d.alerts && d.alerts.length) {
          alertBox.innerHTML = d.alerts.map(a => `<div>⚠️ ${a}</div>`).join("");
          alertBox.classList.add("show");
        }

        const spanText = d.chart_span || `近 ${d.sample_days || 60} 個交易日`;
        const grid = document.getElementById("grid");
        grid.innerHTML = d.dimensions.map(dim => `
          <section class="dim-card">
            <div class="dim-head">
              <div class="dim-title">${dim.name}</div>
              <div class="dim-weight">權重 ${dim.weight}</div>
            </div>
            ${dim.items.map(it => `
              <div class="item" onclick="this.classList.toggle('open')">
                <div class="item-row">
                  <div class="item-name"><span class="dot ${it.light}"></span>${it.label}</div>
                  <div class="item-right">
                    <div class="item-val">${it.value}</div>
                    <div class="item-delta">${it.delta}</div>
                  </div>
                </div>
                <div class="detail">
                  <div class="detail-head">
                    <span>歷史百分位：<strong>PR ${it.pr}</strong></span>
                    <span>${spanText}</span>
                  </div>
                  ${buildSparkline(it.series)}
                  <div>${it.desc}</div>
                </div>
              </div>
            `).join("")}
          </section>
        `).join("");
      } catch (err) {
        document.getElementById("status-badge").textContent = "🛠️ 等待首次抓檔";
        document.getElementById("status-title").textContent = "請先至 GitHub Actions 手動執行一次抓檔";
        document.getElementById("status-summary").textContent = "執行完成並產生 data.json 後，重新整理此頁面即可顯示完整儀表板。";
      }
    }
    init();
  </script>
</body>
</html>
