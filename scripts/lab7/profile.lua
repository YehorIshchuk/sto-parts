-- Профіль навантаження ЛР7: змішаний сценарій роботи мережі СТО.
-- Однаковий для всіх етапів («ДО» і «ПІСЛЯ»), тож метрики порівнянні.
--
--   wrk -t2 -c8 -d60s --timeout 10s -s scripts/lab7/profile.lua http://host
--   ENDPOINT=availability wrk ... -s profile.lua ...   # лише один тип запиту
--
-- Частки запитів:
--   40% availability  — механік шукає, де є деталь (найчастіша операція)
--   25% stock         — перегляд залишків складу (фільтри, пагінація)
--   20% movements     — історія переміщень запчастини
--   10% tree          — дерево складів з агрегованими залишками (дашборд логіста)
--    5% report        — звіт про дефіцит по мережі (важкий аналітичний запит)

local N_PARTS, N_STATIONS, N_WAREHOUSES = 5000, 200, 206
local CATEGORIES = { "%D0%A4%D1%96%D0%BB%D1%8C%D1%82%D1%80%D0%B8", -- Фільтри
                     "%D0%93%D0%B0%D0%BB%D1%8C%D0%BC%D0%B0" }      -- Гальма

local MIX = {
  { "availability", 40 }, { "stock", 25 }, { "movements", 20 }, { "tree", 10 }, { "report", 5 },
}
local only = os.getenv("ENDPOINT")

local function sku() return string.format("P-%06d", math.random(1, N_PARTS)) end

local builders = {
  availability = function()
    return "/api/v1/parts/" .. sku() .. "/availability?station_id=" .. math.random(1, N_STATIONS)
  end,
  stock = function()
    local q = "page=" .. math.random(1, 3) .. "&size=50"
    local r = math.random()
    if r < 0.2 then q = q .. "&low_only=true"
    elseif r < 0.4 then q = q .. "&category=" .. CATEGORIES[math.random(1, #CATEGORIES)] end
    return "/api/v1/warehouses/" .. math.random(1, N_WAREHOUSES) .. "/stock?" .. q
  end,
  movements = function() return "/api/v1/parts/" .. sku() .. "/movements?limit=20" end,
  tree = function() return "/api/v1/warehouses/tree" end,
  report = function() return "/api/v1/reports/low-stock" end,
}

local threads, counter = {}, 0
function setup(thread)
  counter = counter + 1
  thread:set("tid", counter)
  table.insert(threads, thread)
end

function init(args)
  -- Фіксований seed на потік: однакова послідовність запитів на кожному етапі.
  math.randomseed(1000 + tid)
end

function request()
  local name = only
  if not name then
    local r, acc = math.random(1, 100), 0
    for _, entry in ipairs(MIX) do
      acc = acc + entry[2]
      if r <= acc then name = entry[1]; break end
    end
  end
  return wrk.format("GET", builders[name]())
end

function done(summary, latency, requests)
  local e = summary.errors
  local errors = e.connect + e.read + e.write + e.timeout + e.status
  io.write(string.format(
    'RESULT {"requests": %d, "duration_s": %.2f, "rps": %.2f, "lat_avg_ms": %.2f, ' ..
    '"ok_rps": %.2f, "lat_p50_ms": %.2f, "lat_p95_ms": %.2f, "lat_p99_ms": %.2f, "lat_max_ms": %.2f, ' ..
    '"errors": %d, "timeouts": %d, "non_2xx": %d, "error_rate_pct": %.3f}\n',
    summary.requests, summary.duration / 1e6, summary.requests / (summary.duration / 1e6),
    latency.mean / 1000, (summary.requests - errors) / (summary.duration / 1e6),
    latency:percentile(50) / 1000, latency:percentile(95) / 1000,
    latency:percentile(99) / 1000, latency.max / 1000,
    errors, e.timeout, e.status, 100 * errors / math.max(summary.requests, 1)))
end
