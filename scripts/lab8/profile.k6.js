// Профіль навантаження ЛР8 для k6 — альтернатива wrk2 (напр. на macOS: brew install k6).
// Постійна інтенсивність запитів (open model, executor constant-arrival-rate) і той самий
// змішаний сценарій, що й scripts/lab7/profile.lua.
//
//   k6 run -q -e BASE_URL=http://192.168.64.6 -e RATE=1000 -e DURATION=60m scripts/lab8/profile.k6.js
//
// Наприкінці друкує рядок `RESULT {...}` у тому ж форматі, що й Lua-профіль wrk/wrk2,
// тож soak.sh / stress.sh / analyze_*.py працюють однаково з обома генераторами.
import http from "k6/http";

const BASE = __ENV.BASE_URL || "http://localhost";
const N_PARTS = 5000;
const N_STATIONS = 200;
const N_WAREHOUSES = 206;
const CATEGORIES = ["%D0%A4%D1%96%D0%BB%D1%8C%D1%82%D1%80%D0%B8", "%D0%93%D0%B0%D0%BB%D1%8C%D0%BC%D0%B0"];
const MIX = [["availability", 40], ["stock", 25], ["movements", 20], ["tree", 10], ["report", 5]];

export const options = {
  discardResponseBodies: true,
  summaryTrendStats: ["avg", "min", "med", "max", "p(50)", "p(95)", "p(99)"],
  scenarios: {
    load: {
      executor: "constant-arrival-rate",
      rate: Number(__ENV.RATE || 360),
      timeUnit: "1s",
      duration: __ENV.DURATION || "60s",
      preAllocatedVUs: Number(__ENV.VUS || 100),
      maxVUs: Number(__ENV.MAX_VUS || 1000),
    },
  },
};

const rnd = (lo, hi) => lo + Math.floor(Math.random() * (hi - lo + 1));
const sku = () => "P-" + String(rnd(1, N_PARTS)).padStart(6, "0");

const builders = {
  availability: () => `/api/v1/parts/${sku()}/availability?station_id=${rnd(1, N_STATIONS)}`,
  stock: () => {
    let q = `page=${rnd(1, 3)}&size=50`;
    const r = Math.random();
    if (r < 0.2) q += "&low_only=true";
    else if (r < 0.4) q += "&category=" + CATEGORIES[rnd(0, CATEGORIES.length - 1)];
    return `/api/v1/warehouses/${rnd(1, N_WAREHOUSES)}/stock?${q}`;
  },
  movements: () => `/api/v1/parts/${sku()}/movements?limit=20`,
  tree: () => "/api/v1/warehouses/tree",
  report: () => "/api/v1/reports/low-stock",
};

function pick() {
  if (__ENV.ENDPOINT) return __ENV.ENDPOINT;
  const r = rnd(1, 100);
  let acc = 0;
  for (const [name, weight] of MIX) {
    acc += weight;
    if (r <= acc) return name;
  }
  return "availability";
}

export default function () {
  const name = pick();
  http.get(BASE + builders[name](), { tags: { name }, timeout: "10s" });
}

export function handleSummary(data) {
  const m = data.metrics;
  const d = m.http_req_duration.values;
  const count = m.http_reqs.values.count;
  const failed = m.http_req_failed ? m.http_req_failed.values.passes : 0;
  const dur = data.state.testRunDurationMs / 1000;
  const r2 = (x) => Math.round(x * 100) / 100;
  const result = {
    requests: count,
    duration_s: r2(dur),
    rps: r2(count / dur),
    lat_avg_ms: r2(d.avg),
    ok_rps: r2((count - failed) / dur),
    lat_min_ms: r2(d.min),
    lat_p50_ms: r2(d["p(50)"]),
    lat_p95_ms: r2(d["p(95)"]),
    lat_p99_ms: r2(d["p(99)"]),
    lat_max_ms: r2(d.max),
    errors: failed,
    timeouts: 0,
    non_2xx: failed,
    error_rate_pct: Math.round((100000 * failed) / Math.max(count, 1)) / 1000,
    // запити, які k6 не встиг надіслати за розкладом (система не встигає) — ознака перевантаження
    dropped_iterations: m.dropped_iterations ? m.dropped_iterations.values.count : 0,
  };
  return { stdout: "RESULT " + JSON.stringify(result) + "\n" };
}
