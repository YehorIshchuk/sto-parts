// Скріншоти графіків Prometheus UI за період тесту (для звіту, якщо Grafana недоступна).
//
//   NODE_PATH=<node_modules з puppeteer> node scripts/lab8/prom_screenshots.js <start_unix> <end_unix>
// Результат: docs/lab8/charts/prometheus_*.png
const path = require("path");
const puppeteer = require("puppeteer");

const PROM = process.env.PROM_URL || "http://localhost:9090";
const OUT = path.resolve(__dirname, "../../docs/lab8/charts");
const [start, end] = process.argv.slice(2).map(Number);
const rangeS = end - start;

const PANELS = [
  ["rps", 'sum by (instance) (rate(http_requests_total{job="api"}[1m]))'],
  ["p95", '1000 * histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="api"}[1m])))'],
  ["rss", 'process_resident_memory_bytes{job="api"} / 1048576'],
  ["cpu", '100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[1m])))'],
  ["pg_connections", 'sum by (state) (pg_stat_activity_count{datname="sto_parts"})'],
];

(async () => {
  const browser = await puppeteer.launch({
    executablePath: process.env.CHROME || "/usr/bin/google-chrome",
    args: ["--no-sandbox", "--disable-gpu"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1400, height: 900, deviceScaleFactor: 1 });
  const endIso = new Date(end * 1000).toISOString().replace("T", " ").slice(0, 19);
  for (const [name, expr] of PANELS) {
    const url = `${PROM}/graph?g0.expr=${encodeURIComponent(expr)}&g0.tab=0&g0.stacked=0` +
      `&g0.show_exemplars=0&g0.range_input=${Math.ceil(rangeS / 60)}m` +
      `&g0.end_input=${encodeURIComponent(endIso)}&g0.moment_input=${encodeURIComponent(endIso)}`;
    await page.goto(url, { waitUntil: "networkidle0" });
    await new Promise((r) => setTimeout(r, 1500));
    await page.screenshot({ path: `${OUT}/prometheus_${name}.png`, fullPage: false });
    console.log("ok", name);
  }
  await browser.close();
})();
