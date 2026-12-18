--[[
  VONALŐR — Fődiszpécser
  futar_bridge.lua (openOMSI read-only telemetry bridge)

  STRICTLY READ-ONLY:
  - NEVER calls state-mutating/write APIs
  - NEVER draws in-game UI
  - Only reads variables and sends UDP JSON telemetry

  Transport:
  - Every 1.0s via omsi.every(1.0, ...)
  - JSON serialized with a pure-Lua encoder (no external libs)
  - UDP to 127.0.0.1:9876 via omsi.send
]]

local UDP_HOST = "127.0.0.1"
local UDP_PORT = 9876
local SEND_INTERVAL_SEC = 1.0
local DEBUG_KEYS_ONCE = true -- one-shot diagnostic of OMSI delay/timetable keys
local ENABLE_API_PROBE = true -- one-shot read-only enumeration of openOMSI API/timetable tables
local API_PROBE_DONE = false
local API_PROBE_MAX_KEYS = 120
local API_PROBE_MAX_VALUE_LEN = 96

-- -------------------------
-- Safe helpers (read-only)
-- -------------------------
local function safe_tostring(v)
  if v == nil then return "" end
  local ok, s = pcall(tostring, v)
  if ok and s ~= nil then return s end
  return ""
end

local function safe_number(v)
  if v == nil then return nil end
  if type(v) == "number" then
    if v ~= v or v == math.huge or v == -math.huge then return nil end
    return v
  end
  if type(v) == "boolean" then return v and 1 or 0 end
  if type(v) == "string" then
    local n = tonumber(v)
    if n ~= nil and n == n and n ~= math.huge and n ~= -math.huge then return n end
  end
  return nil
end

local function safe_bool(v)
  if v == nil then return nil end
  if type(v) == "boolean" then return v end
  if type(v) == "number" then return v ~= 0 end
  if type(v) == "string" then
    local s = string.lower((v:gsub("^%s*(.-)%s*$", "%1")))
    if s == "true" or s == "1" or s == "yes" or s == "y" or s == "on" then return true end
    if s == "false" or s == "0" or s == "no" or s == "n" or s == "off" then return false end
  end
  return nil
end

local function clamp(x, lo, hi)
  if x == nil then return nil end
  if x < lo then return lo end
  if x > hi then return hi end
  return x
end

local function note_found(found, key, value)
  if found == nil or key == nil or value == nil then return end
  found[key] = value
end

local function trim_string(s, max_len)
  s = safe_tostring(s):gsub("^%s*(.-)%s*$", "%1")
  if max_len and #s > max_len then s = s:sub(1, max_len) .. "..." end
  return s
end

local function probe_value(v)
  if v == nil then return "nil" end
  local tv = type(v)
  if tv == "number" then
    if v ~= v or v == math.huge or v == -math.huge then return "invalid-number" end
    return v
  elseif tv == "boolean" then
    return v
  elseif tv == "string" then
    return trim_string(v, API_PROBE_MAX_VALUE_LEN)
  elseif tv == "function" then
    return "function"
  elseif tv == "table" then
    local n = 0
    for _ in pairs(v) do n = n + 1 end
    return "table(keys=" .. tostring(n) .. ")"
  end
  return tv
end

-- Read first available OMSI variable from a list of candidate names.
-- Wrapped in pcall so missing variables/maps never throw.
-- openOMSI exposes omsi.var(name) and omsi.str(name); keep legacy getVar fallback.
local function read_var(candidates)
  if type(candidates) == "string" then candidates = { candidates } end
  for _, name in ipairs(candidates) do
    -- openOMSI: omsi.var(name) first
    local ok, value = pcall(function()
      if omsi and omsi.var then
        return omsi.var(name)
      end
      return nil
    end)
    if ok and value ~= nil then
      return value, name
    end

    -- openOMSI: omsi.str(name) for string candidates
    local ok2, value2 = pcall(function()
      if omsi and omsi.str then
        return omsi.str(name)
      end
      return nil
    end)
    if ok2 and value2 ~= nil then
      return value2, name
    end

    -- Legacy fallback
    local ok3, value3 = pcall(function()
      if omsi and omsi.getVar then
        return omsi.getVar(name)
      end
      return nil
    end)
    if ok3 and value3 ~= nil then
      return value3, name
    end
  end
  return nil, nil
end

local function read_number(candidates)
  local v = read_var(candidates)
  return safe_number(v)
end

local function read_bool(candidates)
  local v = read_var(candidates)
  return safe_bool(v)
end

local function read_string(candidates)
  local v = read_var(candidates)
  if v == nil then return nil end
  local s = safe_tostring(v)
  -- Trim
  s = s:gsub("^%s*(.-)%s*$", "%1")
  if s == "" then return nil end
  return s
end

-- One-shot, read-only enumeration of the openOMSI Lua surface.
-- Nothing is called here except omsi.game.has (a read-only availability check).
-- The result is sent once in debug_probe.api and kept by the backend.
local function probe_api_surface()
  if not ENABLE_API_PROBE or API_PROBE_DONE then return nil end
  API_PROBE_DONE = true

  local out = {}
  local budget = { left = API_PROBE_MAX_KEYS }

  local function add(root, key, value)
    if budget.left <= 0 then return end
    budget.left = budget.left - 1
    out[root] = out[root] or {}
    out[root][tostring(key)] = probe_value(value)
  end

  local function scan(rootName, getter, filter, limit)
    local ok, tbl = pcall(getter)
    if not ok or type(tbl) ~= "table" then
      out[rootName] = "unavailable"
      return
    end
    local entries = {}
    for k, v in pairs(tbl) do
      local ks = tostring(k)
      if not filter or filter(ks) then
        entries[#entries + 1] = { k = k, v = v, s = ks }
      end
    end
    table.sort(entries, function(a, b) return a.s < b.s end)
    local used = 0
    for _, entry in ipairs(entries) do
      if used >= limit or budget.left <= 0 then break end
      add(rootName, entry.k, entry.v)
      used = used + 1
    end
  end

  if omsi then
    scan("omsi.duty", function() return omsi.duty end, nil, 20)
    scan("omsi.timetable", function() return omsi.timetable end, nil, 12)
    scan("omsi.world", function() return omsi.world end, nil, 12)
    scan("omsi.game", function() return omsi.game end, nil, 16)
    scan("omsi", function() return omsi end, nil, 36)
  end

  local global_filter = function(k)
    local lk = string.lower(k)
    local tokens = {
      "omsi", "duty", "timetable", "schedule", "trip", "stop",
      "delay", "info", "world", "game", "gettt", "hof"
    }
    for _, tok in ipairs(tokens) do
      if lk:find(tok, 1, true) ~= nil then return true end
    end
    return false
  end
  scan("_G", function() return _G end, global_filter, 20)

  -- Bounded read-only sample of the real timetable data structures. This is the
  -- one-shot part that shows where line/tour/trip/stop timing actually lives.
  local sample = {}
  local okLines, lines = pcall(function()
    if omsi and omsi.timetable and omsi.timetable.lines then return omsi.timetable.lines() end
    return nil
  end)
  if okLines and type(lines) == "table" then
    sample.line_count = #lines
    sample.lines = {}
    for i = 1, math.min(#lines, 3) do
      local line = lines[i]
      if type(line) == "table" then
        sample.lines[#sample.lines + 1] = {
          name = trim_string(line.name, 64),
          user_allowed = line.user_allowed,
          tour_count = type(line.tours) == "table" and #line.tours or nil,
        }
      end
    end

    local firstLine = type(lines[1]) == "table" and lines[1] or nil
    local firstTour = firstLine and type(firstLine.tours) == "table" and firstLine.tours[1] or nil
    if firstLine and firstTour then
      local lineName = trim_string(firstLine.name, 64)
      local tourNumber = firstTour.number or firstTour.tour or "1"
      sample.selected = { line = lineName, tour = trim_string(tourNumber, 32) }

      local okTour, tour = pcall(function()
        if omsi and omsi.timetable and omsi.timetable.tour then
          return omsi.timetable.tour(lineName, tourNumber)
        end
        return nil
      end)
      if okTour and type(tour) == "table" then
        local trip = type(tour.trips) == "table" and tour.trips[1] or nil
        if type(trip) == "table" then
          local dep, arr = safe_number(trip.departure), safe_number(trip.arrival)
          local runtime = nil
          if dep ~= nil and arr ~= nil then runtime = arr - dep end
          sample.tour_sample = {
            line = trim_string(trip.line, 64),
            terminus = trim_string(trip.terminus, 64),
            departure = dep,
            arrival = arr,
            runtime_sec = runtime,
            stop_count = type(trip.stops) == "table" and #trip.stops or nil,
          }
        end
      end

      local okStops, stops = pcall(function()
        if omsi and omsi.timetable and omsi.timetable.stops then
          return omsi.timetable.stops(lineName, tourNumber, 1)
        end
        return nil
      end)
      if okStops and type(stops) == "table" then
        sample.stop_sample = {}
        for i = 1, math.min(#stops, 3) do
          local stop = stops[i]
          if type(stop) == "table" then
            sample.stop_sample[#sample.stop_sample + 1] = {
              trip = safe_number(stop.trip),
              name = trim_string(stop.name, 64),
              departure = safe_number(stop.departure),
            }
          end
        end
      end
    end
  end
  out.timetable_sample = sample

  local availability = {}
  local function has(name)
    local ok, v = pcall(function()
      if omsi and omsi.game and omsi.game.has then return omsi.game.has(name) end
      return nil
    end)
    availability[name] = (ok and v == true) or false
  end
  has("duty.delay")
  has("duty.get")
  has("duty.stops")
  has("duty.tour")
  has("timetable.tour")
  has("world.time")
  has("info")
  has("info_value")
  has("game.query")
  out.api_available = availability
  out.key_budget = API_PROBE_MAX_KEYS
  out.probed_key_count = API_PROBE_MAX_KEYS - budget.left
  return out
end

-- -------------------------
-- Pure-Lua JSON encoder
-- -------------------------
local function json_escape(str)
  str = safe_tostring(str)
  str = str:gsub("\\", "\\\\")
  str = str:gsub("\"", "\\\"")
  str = str:gsub("\b", "\\b")
  str = str:gsub("\f", "\\f")
  str = str:gsub("\n", "\\n")
  str = str:gsub("\r", "\\r")
  str = str:gsub("\t", "\\t")
  -- control chars
  str = str:gsub("[%z\1-\31]", function(c)
    return string.format("\\u%04x", string.byte(c))
  end)
  return str
end

local function is_array(t)
  if type(t) ~= "table" then return false end
  local n = 0
  for k, _ in pairs(t) do
    if type(k) ~= "number" or k < 1 or math.floor(k) ~= k then
      return false
    end
    if k > n then n = k end
  end
  -- ensure no holes (simple check)
  for i = 1, n do
    if t[i] == nil then return false end
  end
  return true, n
end

local function encode_json(v, seen)
  local tv = type(v)
  if v == nil then
    return "null"
  elseif tv == "boolean" then
    return v and "true" or "false"
  elseif tv == "number" then
    if v ~= v or v == math.huge or v == -math.huge then
      return "null"
    end
    -- Prefer integer formatting when exact
    if math.floor(v) == v and math.abs(v) < 1e15 then
      return string.format("%.0f", v)
    end
    return string.format("%.6f", v):gsub("(%..-)0+$", "%1"):gsub("%.$", ".0")
  elseif tv == "string" then
    return "\"" .. json_escape(v) .. "\""
  elseif tv == "table" then
    seen = seen or {}
    if seen[v] then return "\"[circular]\"" end
    seen[v] = true

    local arr, n = is_array(v)
    if arr then
      local parts = {}
      for i = 1, n do
        parts[#parts + 1] = encode_json(v[i], seen)
      end
      seen[v] = nil
      return "[" .. table.concat(parts, ",") .. "]"
    else
      local parts = {}
      -- deterministic-ish order: collect keys and sort string keys
      local keys = {}
      for k, _ in pairs(v) do keys[#keys + 1] = k end
      table.sort(keys, function(a, b) return safe_tostring(a) < safe_tostring(b) end)
      for _, k in ipairs(keys) do
        local keyStr = safe_tostring(k)
        parts[#parts + 1] = "\"" .. json_escape(keyStr) .. "\":" .. encode_json(v[k], seen)
      end
      seen[v] = nil
      return "{" .. table.concat(parts, ",") .. "}"
    end
  else
    return "\"" .. json_escape(safe_tostring(v)) .. "\""
  end
end

-- -------------------------
-- Telemetry collection
-- -------------------------
local prev_speed_mps = nil
local prev_time_unix = nil

local function get_time_unix()
  -- Prefer os.time() (seconds). OMSI Lua usually provides os.time.
  local ok, t = pcall(function() return os.time() end)
  if ok and type(t) == "number" then return t end
  return 0
end

local function read_speed_kmh()
  -- Native openOMSI helper (read-only), preferred when available.
  local okSpeed, speedVal = pcall(function()
    if omsi and omsi.speed then
      return omsi.speed()
    end
    return nil
  end)
  if okSpeed then
    local n = safe_number(speedVal)
    if n ~= nil then return n end
  end

  local v = read_number({
    "Velocity", "velocity", "Geschwindigkeit", "speed", "Speed", "v_kmh", "V_KMH"
  })
  if v == nil then return 0.0 end
  -- Some OMSI variables are m/s (Velocity is usually km/h in many buses, but can vary).
  -- Heuristic: if value is small (< 60) and another km/h-like name missing, still could be m/s.
  -- But we avoid guessing wrongly; prefer known km/h names. If it came from a generic m/s var, convert.
  -- We'll handle common case: "Velocity" is km/h in OMSI vehicle vars.
  return v
end

local function read_speed_limit_kmh()
  local v = read_number({
    "speedlimit", "SpeedLimit", "speed_limit", "limit", "Limit", "v_limit", "AI_SpeedLimit", "Traffic_SpeedLimit"
  })
  if v == nil then return nil end
  if v <= 0 then return nil end
  -- If it's in m/s (unlikely but possible), convert when very small compared to typical limits.
  if v > 0 and v <= 40 then
    -- could be either 30 km/h zone or 11 m/s; ambiguous. keep as-is (km/h is more common)
    return v
  end
  return v
end

local DELAY_CANDIDATES = {
  "Delay", "delay", "Schedule_delay", "schedule_delay", "ScheduleDelay", "scheduleDelay",
  "timetable_delay", "Timetable_Delay", "time_diff", "Time_Diff", "time_difference", "Time_Difference",
  "schedule_time_diff", "Schedule_Time_Diff", "schedule_deviation", "Schedule_Deviation",
  "Fahrplanverspaetung", "Fahrplanverspätung", "fahrplan_delay", "Fahrplan_Delay",
  "delay_sec", "Delay_sec", "delay_seconds", "DelaySeconds", "delay_s", "Delay_s",
  "IBIS_delay", "IBIS_Delay", "IBIS_delay_sec", "IBIS_Delay_sec", "IBIS_delay_s",
  "IBIS_Late", "IBIS_Late_sec", "Late", "Verspaetung", "Verspätung",
  "Verspaetung_sec", "Verspätung_sec", "DM_ScheduleDelay", "dm_delay",
  "schedule_active_delay", "Schedule_Active_Delay", "Delay_Absolute", "delay_absolute"
}

local function read_delay_sec(found)
  -- OMSI delay convention varies. Spec requires: positive = late, negative = early.
  -- openOMSI authoritative sources first (all read-only).
  local sources = {
    { "omsi.duty.delay()", function()
        if omsi and omsi.duty and omsi.duty.delay then return omsi.duty.delay() end
        return nil
      end },
    { "omsi.info.delay", function()
        if omsi and omsi.info_value then return omsi.info_value("delay") end
        if omsi and omsi.info then
          local i = omsi.info()
          return type(i) == "table" and i.delay or nil
        end
        return nil
      end },
    { "omsi.duty.get().delay", function()
        if omsi and omsi.duty and omsi.duty.get then
          local d = omsi.duty.get()
          return type(d) == "table" and d.delay or nil
        end
        return nil
      end },
    { "omsi.game.query(GetTTDelay)", function()
        if omsi and omsi.game and omsi.game.query then return omsi.game.query("GetTTDelay") end
        return nil
      end },
    { "omsi.delay()", function()
        if omsi and omsi.delay then return omsi.delay() end
        return nil
      end },
    { "omsi.schedule_delay()", function()
        if omsi and omsi.schedule_delay then return omsi.schedule_delay() end
        return nil
      end },
    { "omsi.get_delay()", function()
        if omsi and omsi.get_delay then return omsi.get_delay() end
        return nil
      end },
    { "omsi.timetable.delay()", function()
        if omsi and omsi.timetable and omsi.timetable.delay then return omsi.timetable.delay() end
        return nil
      end },
    { "omsi.schedule.delay()", function()
        if omsi and omsi.schedule and omsi.schedule.delay then return omsi.schedule.delay() end
        return nil
      end },
    { "omsi.trip.delay()", function()
        if omsi and omsi.trip and omsi.trip.delay then return omsi.trip.delay() end
        return nil
      end },
  }
  for _, src in ipairs(sources) do
    local ok, value = pcall(src[2])
    if ok then
      local n = safe_number(value)
      if n ~= nil then
        note_found(found, src[1], n)
        return n
      end
    end
  end

  local v, name = read_var(DELAY_CANDIDATES)
  if v ~= nil then
    local n = safe_number(v)
    if n ~= nil then
      note_found(found, "omsi.var(" .. tostring(name) .. ")", n)
      -- Heuristic: values are assumed seconds.
      return n
    end
  end

  -- Some systems expose minutes
  local m, mname = read_var({
    "Delay_min", "delay_min", "Delay_minutes", "delay_minutes",
    "Verspaetung_min", "Verspätung_min", "IBIS_delay_min", "IBIS_Delay_min"
  })
  if m ~= nil then
    local n = safe_number(m)
    if n ~= nil then
      note_found(found, "omsi.var(" .. tostring(mname) .. ")*60", n * 60.0)
      return n * 60.0
    end
  end

  -- Unknown/unavailable: return nil (do NOT fake +00:00 on-time).
  return nil
end

-- Read total/elapsed/remaining trip timing from the openOMSI duty/timetable API.
-- All calls are read-only getters. Times are seconds since service-day midnight.
local function read_trip_timing(found)
  local result = {
    scheduled_runtime_sec = nil,
    elapsed_runtime_sec = nil,
    remaining_runtime_sec = nil,
    completion_pct = nil,
  }

  local okDuty, duty = pcall(function()
    if omsi and omsi.duty and omsi.duty.get then return omsi.duty.get() end
    return nil
  end)
  if okDuty and type(duty) == "table" then
    note_found(found, "omsi.duty.get().line", trim_string(duty.line, 64))
    note_found(found, "omsi.duty.get().trip", safe_number(duty.trip))
    note_found(found, "omsi.duty.get().trips", safe_number(duty.trips))
    note_found(found, "omsi.duty.get().departure", safe_number(duty.departure))
    note_found(found, "omsi.duty.get().arrival", safe_number(duty.arrival))

    local dep = safe_number(duty.departure)
    local arr = safe_number(duty.arrival)
    if dep ~= nil and arr ~= nil then
      local runtime = arr - dep
      if runtime < 0 then runtime = runtime + 86400 end
      if runtime > 0 and runtime < 172800 then
        result.scheduled_runtime_sec = runtime
        note_found(found, "omsi.duty.get().arrival-departure", runtime)
      end
    end

    local stops = duty.stops
    if type(stops) ~= "table" or #stops == 0 then
      local okStops, s = pcall(function()
        if omsi and omsi.duty and omsi.duty.stops then return omsi.duty.stops() end
        return nil
      end)
      if okStops and type(s) == "table" then stops = s end
    end
    if type(stops) == "table" and #stops > 0 then
      note_found(found, "omsi.duty.stops.count", #stops)
      local firstStop, lastStop = stops[1], stops[#stops]
      if result.scheduled_runtime_sec == nil and type(firstStop) == "table" and type(lastStop) == "table" then
        local fd = safe_number(firstStop.departure or firstStop.arrival)
        local la = safe_number(lastStop.arrival or lastStop.departure)
        if fd ~= nil and la ~= nil then
          local runtime = la - fd
          if runtime < 0 then runtime = runtime + 86400 end
          if runtime > 0 and runtime < 172800 then
            result.scheduled_runtime_sec = runtime
            note_found(found, "omsi.duty.stops[last].arrival-[first].departure", runtime)
          end
        end
      end
    end

    local clock = nil
    local okClock, cv = pcall(function()
      if omsi and omsi.world and omsi.world.time then return omsi.world.time() end
      if omsi and omsi.info_value then return omsi.info_value("clock") end
      return nil
    end)
    if okClock then clock = safe_number(cv) end
    if clock ~= nil then
      note_found(found, "omsi.world.time()", clock)
      if dep ~= nil then
        local elapsed = clock - dep
        if elapsed < 0 then elapsed = elapsed + 86400 end
        if elapsed >= 0 and elapsed < 172800 then
          result.elapsed_runtime_sec = elapsed
          note_found(found, "omsi.world.time()-departure", elapsed)
        end
      end
      if arr ~= nil then
        local remaining = arr - clock
        if remaining < 0 then remaining = remaining + 86400 end
        if remaining >= 0 and remaining < 172800 then
          result.remaining_runtime_sec = remaining
          note_found(found, "arrival-omsi.world.time()", remaining)
        end
      end
    end
  end

  local okInfo, info = pcall(function()
    if omsi and omsi.info then return omsi.info() end
    return nil
  end)
  if okInfo and type(info) == "table" then
    note_found(found, "omsi.info().next_stop_number", safe_number(info.next_stop_number))
    note_found(found, "omsi.info().stops", safe_number(info.stops))
    local n = safe_number(info.next_stop_number)
    local total = safe_number(info.stops)
    if n ~= nil and total ~= nil and total > 0 then
      local pct = clamp(((n - 1) / math.max(total - 1, 1)) * 100.0, 0.0, 100.0)
      if pct ~= nil then
        result.completion_pct = pct
        note_found(found, "(next_stop_number-1)/(stops-1)*100", pct)
      end
    end
  end

  if result.completion_pct == nil and result.scheduled_runtime_sec ~= nil and result.elapsed_runtime_sec ~= nil then
    local pct = clamp((result.elapsed_runtime_sec / result.scheduled_runtime_sec) * 100.0, 0.0, 100.0)
    if pct ~= nil then
      result.completion_pct = pct
      note_found(found, "(clock-departure)/(arrival-departure)*100", pct)
    end
  end

  return result
end

local function read_scheduled_runtime_sec(found, timing)
  timing = timing or read_trip_timing(found)
  if timing.scheduled_runtime_sec ~= nil then return timing.scheduled_runtime_sec end

  local v, name = read_var({
    "Schedule_Runtime", "schedule_runtime", "Fahrplan_Sollzeit", "Sollfahrzeit",
    "scheduled_runtime_sec", "trip_runtime_sec", "Line_Runtime", "Tour_Runtime"
  })
  if v ~= nil then
    local n = safe_number(v)
    if n ~= nil then
      note_found(found, "omsi.var(" .. tostring(name) .. ")", n)
      -- Heuristic: if it looks like minutes (e.g. 45) and bus route runtime unlikely in seconds, convert.
      if n > 0 and n < 240 then
        note_found(found, "omsi.var(" .. tostring(name) .. ")*60", n * 60.0)
        return n * 60.0
      end
      return n
    end
  end

  local mins, minsName = read_var({ "Schedule_Runtime_min", "scheduled_runtime_min", "Sollfahrzeit_min" })
  if mins ~= nil then
    local n = safe_number(mins)
    if n ~= nil then
      note_found(found, "omsi.var(" .. tostring(minsName) .. ")*60", n * 60.0)
      return n * 60.0
    end
  end

  -- Unknown/unavailable: return nil (do NOT fake a runtime).
  return nil
end

local function read_tour_completion_pct(found, timing)
  timing = timing or read_trip_timing(found)
  if timing.completion_pct ~= nil then return timing.completion_pct end

  -- Native helper fallbacks (read-only), if available.
  local nativeSources = {
    { "omsi.trip.progress()", function()
        if omsi and omsi.trip and omsi.trip.progress then return omsi.trip.progress() end
        return nil
      end },
    { "omsi.route.progress()", function()
        if omsi and omsi.route and omsi.route.progress then return omsi.route.progress() end
        return nil
      end },
    { "omsi.timetable.progress()", function()
        if omsi and omsi.timetable and omsi.timetable.progress then return omsi.timetable.progress() end
        return nil
      end },
  }
  for _, src in ipairs(nativeSources) do
    local ok, value = pcall(src[2])
    if ok then
      local nv = safe_number(value)
      if nv ~= nil then
        local pct = nv
        if nv >= 0 and nv <= 1.0 then pct = nv * 100.0 end
        pct = clamp(pct, 0.0, 100.0)
        if pct ~= nil then
          note_found(found, src[1], pct)
          return pct
        end
      end
    end
  end

  local v, name = read_var({
    "tour_completion", "Tour_Completion", "trip_progress", "Trip_Progress",
    "route_progress", "Route_Progress", "Fahrfortschritt", "progress_pct",
    "progress", "Progress", "TripProgress", "RouteProgress", "TourProgress",
    "trip_progress_pct", "route_progress_pct"
  })
  if v == nil then return nil end
  local n = safe_number(v)
  if n == nil then return nil end
  local pct = n
  if n >= 0 and n <= 1.0 then pct = n * 100.0 end
  pct = clamp(pct, 0.0, 100.0)
  if pct ~= nil then note_found(found, "omsi.var(" .. tostring(name) .. ")", pct) end
  return pct
end

local function read_route()
  local s = read_string({
    "IBIS_line", "IBIS_Line", "IBIS_Linie", "Linie", "line", "Route", "route", "ActRoute", "schedule_line"
  })
  if s and s ~= "" then return s end

  -- Native openOMSI duty helper fallback (read-only).
  local okDuty, duty = pcall(function()
    if omsi and omsi.duty and omsi.duty.get then
      return omsi.duty.get()
    end
    return nil
  end)
  if okDuty and type(duty) == "table" then
    local line = duty.line or duty.Line or duty.route or duty.Route
    local lineStr = safe_tostring(line):gsub("^%s*(.-)%s*$", "%1")
    if lineStr ~= "" then return lineStr end
  end

  return ""
end

local function read_bus_type()
  local s = read_string({
    "Bus_Type", "bus_type", "Vehicle_Type", "vehicle_type", "omsi_bus_type", "model", "BusName"
  })
  if s and s ~= "" then return s end

  -- Native openOMSI helpers (read-only) fallback.
  local okVeh, veh = pcall(function()
    if omsi and omsi.vehicle then
      return omsi.vehicle()
    end
    return nil
  end)
  if okVeh then
    local vehStr = safe_tostring(veh):gsub("^%s*(.-)%s*$", "%1")
    if vehStr ~= "" then return vehStr end
  end

  local okModel, model = pcall(function()
    if omsi and omsi.vehicle_model then
      return omsi.vehicle_model()
    end
    return nil
  end)
  if okModel then
    local modelStr = safe_tostring(model):gsub("^%s*(.-)%s*$", "%1")
    if modelStr ~= "" then return modelStr end
  end

  return ""
end

local function read_current_stop()
  local s = read_string({
    "IBIS_busstop_name", "IBIS_Busstop_Name", "Busstop_Name", "busstop_name",
    "current_stop", "Current_Stop", "stop_name", "halte_name", "Haltestelle"
  })
  if s and s ~= "" then return s end

  -- Native openOMSI duty helper fallback (read-only).
  local okDuty, duty = pcall(function()
    if omsi and omsi.duty and omsi.duty.get then
      return omsi.duty.get()
    end
    return nil
  end)
  if okDuty and type(duty) == "table" then
    local stop = duty.terminus or duty.Terminus or duty.sign or duty.Sign or duty.destination or duty.Destination
    local stopStr = safe_tostring(stop):gsub("^%s*(.-)%s*$", "%1")
    if stopStr ~= "" then return stopStr end
  end

  return nil
end

local function read_next_stops(max_n, found)
  -- openOMSI duty API is authoritative: omsi.duty.stops() / duty.get().stops
  -- plus the next stop number from omsi.info().
  local okStops, apiStops = pcall(function()
    if omsi and omsi.duty and omsi.duty.stops then return omsi.duty.stops() end
    return nil
  end)
  local okDuty, duty = pcall(function()
    if omsi and omsi.duty and omsi.duty.get then return omsi.duty.get() end
    return nil
  end)
  local stops = okStops and type(apiStops) == "table" and apiStops or nil
  if stops == nil and okDuty and type(duty) == "table" and type(duty.stops) == "table" then
    stops = duty.stops
  end

  local nextIndex = nil
  local okInfo, info = pcall(function()
    if omsi and omsi.info_value then
      local n = omsi.info_value("next_stop_number")
      if n ~= nil then return n end
    end
    if omsi and omsi.info then
      local i = omsi.info()
      return type(i) == "table" and i.next_stop_number or nil
    end
    return nil
  end)
  if okInfo then nextIndex = safe_number(info) end
  if nextIndex == nil and okDuty and type(duty) == "table" and type(duty.next_stop) == "table" then
    nextIndex = safe_number(duty.next_stop.number)
  end
  if nextIndex == nil and type(stops) == "table" then
    for i, s in ipairs(stops) do
      if type(s) == "table" and s.passed ~= true then
        nextIndex = i
        break
      end
    end
  end

  if nextIndex ~= nil and type(stops) == "table" then
    local names = {}
    local i = math.floor(nextIndex)
    while i <= #stops and #names < max_n do
      local s = stops[i]
      if type(s) == "table" then
        if s.passed ~= true then
          local nm = trim_string(s.name or s.stop_name or s.Name, 64)
          if nm ~= "" then names[#names + 1] = nm end
        end
      elseif type(s) == "string" then
        local nm = trim_string(s, 64)
        if nm ~= "" then names[#names + 1] = nm end
      end
      i = i + 1
    end
    if #names > 0 then
      note_found(found, "omsi.duty.stops[].name", names)
      note_found(found, "omsi.info().next_stop_number", math.floor(nextIndex))
      return names
    end
  end

  -- Single next-stop value from info().
  local okNext, nextName = pcall(function()
    if omsi and omsi.info_value then
      local n = omsi.info_value("next_stop")
      if n ~= nil then return n end
    end
    if omsi and omsi.info then
      local i = omsi.info()
      return type(i) == "table" and i.next_stop or nil
    end
    return nil
  end)
  if okNext and nextName ~= nil then
    local nm = trim_string(nextName, 64)
    if nm ~= "" then
      note_found(found, "omsi.info().next_stop", nm)
      return { nm }
    end
  end
  if okDuty and type(duty) == "table" and type(duty.next_stop) == "table" then
    local nm = trim_string(duty.next_stop.name, 64)
    if nm ~= "" then
      note_found(found, "omsi.duty.get().next_stop.name", nm)
      return { nm }
    end
  end

  -- Common OMSI/IBIS naming patterns
  local patterns = {
    "IBIS_next_busstop_name_%d",
    "IBIS_next_busstop_%d",
    "Next_Busstop_Name_%d",
    "next_stop_%d",
    "nextStop%d",
    "Haltestelle_next_%d",
  }
  local out = {}
  for i = 1, max_n do
    local nameFound = nil
    for _, pat in ipairs(patterns) do
      local varName = string.format(pat, i)
      local v = read_string({ varName })
      if v and v ~= "" then
        nameFound = v
        note_found(found, "omsi.var(" .. varName .. ")", v)
        break
      end
    end
    if not nameFound and i == 1 then
      nameFound = read_string({ "IBIS_next_busstop_name", "IBIS_next_busstop", "next_stop", "NextStop" })
      if nameFound then note_found(found, "omsi.var(next_stop)", nameFound) end
    end
    if nameFound then out[#out + 1] = nameFound end
  end

  -- If none found via indexed vars, try a single delimited string
  if #out == 0 then
    local joined, joinedName = read_var({ "IBIS_next_stops", "next_stops" })
    if joined ~= nil then
      local joinedStr = trim_string(joined, 256)
      note_found(found, "omsi.var(" .. tostring(joinedName) .. ")", joinedStr)
      for part in string.gmatch(joinedStr, "([^|,;]+)") do
        local p = part:gsub("^%s*(.-)%s*$", "%1")
        if p ~= "" then
          out[#out + 1] = p
          if #out >= max_n then break end
        end
      end
    end
  end
  return out
end

local function read_doors_open()
  -- Any door open?
  local door_vars = {
    "Door_0", "Door_1", "Door_2", "Door_3", "Door_4", "Door_5",
    "door_0", "door_1", "door_2", "door_3",
    "Doors_Open", "doors_open", "door_open"
  }
  for _, name in ipairs(door_vars) do
    local v = read_number({ name })
    if v ~= nil then
      -- For individual door vars, > 0 means opening/open
      if name:match("Door_%d") or name:match("door_%d") then
        if v > 0.05 then return true end
      else
        if v ~= 0 then return true end
      end
    else
      local b = read_bool({ name })
      if b == true then return true end
    end
  end
  -- If we saw door vars but all closed, return false; if none exist, default false
  return false
end

local function read_electrics_ok()
  local b = read_bool({ "electrics_ok", "Electrics_Ok", "Elec_Busbar_main", "elec_busbar_main" })
  if b ~= nil then return b end
  local n = read_number({ "Elec_Busbar_main", "elec_busbar_main", "Batteriehauptschalter", "battery_main" })
  if n ~= nil then return n > 0.5 end
  -- Default true when unknown (do not create false alarms)
  return true
end

local function read_collision()
  local b = read_bool({ "collision", "Collision", "crash", "Crash" })
  if b ~= nil then return b end
  local n = read_number({ "collision_energy", "Collision_Energy", "crash_energy" })
  if n ~= nil then return n > 0.01 end
  return false
end

local function _clamp_int(v, lo, hi)
  local n = safe_number(v)
  if n == nil then return nil end
  n = math.floor(n)
  if n < lo or n > hi then return nil end
  return n
end

local function read_in_game_clock()
  -- Prefer explicit HMS variables (gives real minute/second, avoids stale "hour only" display).
  local h = _clamp_int(read_number({ "Time_Hour", "time_hour", "Hour", "hour" }), 0, 23)
  local m = _clamp_int(read_number({ "Time_Min", "time_min", "Minute", "minute", "Time_Minute", "time_minute" }), 0, 59)
  local s = _clamp_int(read_number({ "Time_Sec", "time_sec", "Second", "second", "Time_Second", "time_second" }), 0, 59)

  -- Some setups expose total seconds in day.
  if h == nil or m == nil then
    local daySec = read_number({
      "Time", "time", "Time_sec", "time_sec_day", "DayTime", "daytime",
      "SimTime", "simtime", "WorldTime", "world_time"
    })
    if daySec ~= nil and daySec >= 0 and daySec <= 172800 then
      local sec = math.floor(daySec % 86400)
      local hh = math.floor(sec / 3600)
      local mm = math.floor((sec % 3600) / 60)
      local ss = math.floor(sec % 60)
      if h == nil then h = hh end
      if m == nil then m = mm end
      if s == nil then s = ss end
    end
  end

  -- Native openOMSI world time fallback (read-only): seconds in day.
  if h == nil or m == nil then
    local okTime, tv = pcall(function()
      if omsi and omsi.world and omsi.world.time then
        return omsi.world.time()
      end
      return nil
    end)
    if okTime then
      local n = safe_number(tv)
      if n ~= nil and n >= 0 then
        local sec = math.floor(n % 86400)
        local hh = math.floor(sec / 3600)
        local mm = math.floor((sec % 3600) / 60)
        local ss = math.floor(sec % 60)
        if h == nil then h = hh end
        if m == nil then m = mm end
        if s == nil then s = ss end
      end
    end
  end

  if h == nil then return nil end
  if m == nil then m = 0 end
  if s == nil then s = 0 end
  return {
    hour = h,
    minute = m,
    second = s,
    text = string.format("%02d:%02d:%02d", h, m, s),
  }
end

local function read_in_game_hour()
  local clock = read_in_game_clock()
  if clock and clock.hour ~= nil then return clock.hour end
  return nil
end

local function read_ambient_temp_c()
  local v = read_number({
    "Weather_Temperature", "weather_temperature", "Temperature", "temperature",
    "ambient_temp_c", "Cabin_Temp", "T_outside", "Temp_Outside"
  })
  if v == nil then return nil end
  -- sanity range
  if v < -60 or v > 70 then return nil end
  return v
end

local function read_accel_mps2(speed_kmh, dt)
  -- Prefer direct variable if present
  local a = read_number({
    "Acceleration", "acceleration", "accel_mps2", "Accel", "a_mps2", "LongitudinalAcceleration"
  })
  if a ~= nil then
    -- Some buses expose km/h/s; if magnitude is large (>10) assume km/h/s and convert
    if math.abs(a) > 10 and math.abs(a) < 40 then
      return a * (1000.0 / 3600.0)
    end
    return a
  end
  -- Compute from speed delta
  if prev_speed_mps ~= nil and dt ~= nil and dt > 0 then
    local speed_mps = (speed_kmh or 0.0) * (1000.0 / 3600.0)
    return (speed_mps - prev_speed_mps) / dt
  end
  return 0.0
end

local function read_lateral_g(speed_kmh)
  local g = read_number({ "lateral_g", "Lateral_G", "lat_g" })
  if g ~= nil then return g end

  -- Try to compute from yaw rate (rad/s) and speed
  local yaw_rate = read_number({
    "YawRate", "yaw_rate", "yawrate", "Yaw_Rate", "r_yaw", "Drehgeschwindigkeit"
  })
  if yaw_rate ~= nil then
    local speed_mps = (speed_kmh or 0.0) * (1000.0 / 3600.0)
    if math.abs(speed_mps) < 0.1 then return 0.0 end
    -- If yaw_rate seems like deg/s (large values common), convert
    local yr = yaw_rate
    if math.abs(yr) > 3.5 then -- likely deg/s
      yr = yr * (math.pi / 180.0)
    end
    local lat_mps2 = speed_mps * yr
    return lat_mps2 / 9.80665
  end
  return nil
end

local function collect_telemetry()
  local now = get_time_unix()
  local speed_kmh = read_speed_kmh() or 0.0
  local dt = nil
  if prev_time_unix ~= nil and now ~= nil and now > prev_time_unix then
    dt = now - prev_time_unix
  elseif prev_time_unix ~= nil and now ~= nil and now == prev_time_unix then
    dt = SEND_INTERVAL_SEC
  else
    dt = SEND_INTERVAL_SEC
  end
  if dt ~= nil and dt > 5 then dt = SEND_INTERVAL_SEC end

  local accel_mps2 = read_accel_mps2(speed_kmh, dt)
  local lateral_g = read_lateral_g(speed_kmh)

  -- All mapped sources are recorded once per tick in debug_probe.found.
  local found = {}

  local delay_sec_raw = read_delay_sec(found)
  local delay_sec = nil
  if delay_sec_raw ~= nil then
    delay_sec = tonumber(string.format("%.2f", delay_sec_raw)) or delay_sec_raw
  end

  -- openOMSI duty/timetable timing: total, elapsed and remaining trip duration.
  local timing = read_trip_timing(found)

  local clock = read_in_game_clock()
  local in_game_hour = nil
  local in_game_minute = nil
  local in_game_second = nil
  local in_game_time = nil
  if type(clock) == "table" then
    in_game_hour = clock.hour
    in_game_minute = clock.minute
    in_game_second = clock.second
    in_game_time = clock.text
  end

  local progress_raw = read_tour_completion_pct(found, timing)
  local tour_completion_pct = nil
  if progress_raw ~= nil then
    tour_completion_pct = tonumber(string.format("%.2f", progress_raw)) or progress_raw
  end

  local scheduled_runtime_raw = read_scheduled_runtime_sec(found, timing)
  local scheduled_runtime_sec = nil
  if scheduled_runtime_raw ~= nil then
    scheduled_runtime_sec = tonumber(string.format("%.1f", scheduled_runtime_raw)) or scheduled_runtime_raw
  end

  local next_stops = read_next_stops(3, found)

  -- Diagnostic probe: report exactly which OMSI timetable/schedule/delay keys are visible.
  -- This is read-only and sent in the UDP payload under debug_probe so backend/state can show it.
  local probe_names = {}
  local function add_probe(names)
    for _, n in ipairs(names) do probe_names[#probe_names + 1] = n end
  end
  add_probe(DELAY_CANDIDATES)
  add_probe({
    "Delay_min", "delay_min", "Delay_minutes", "delay_minutes",
    "Verspaetung_min", "Verspätung_min", "IBIS_delay_min", "IBIS_Delay_min",
    "Time", "time", "Time_Hour", "time_hour", "Hour", "hour",
    "Time_Min", "time_min", "Minute", "minute", "Time_Sec", "time_sec", "Second", "second",
    "WorldTime", "world_time", "SimTime", "simtime", "DayTime", "daytime",
    "Schedule_Runtime", "schedule_runtime", "Fahrplan_Sollzeit", "Sollfahrzeit",
    "tour_completion", "Tour_Completion", "trip_progress", "Trip_Progress",
    "route_progress", "Route_Progress", "Fahrfortschritt", "progress_pct", "Progress"
  })
  for _, name in ipairs(probe_names) do
    local v = read_var({ name })
    if v ~= nil then
      local sv = safe_number(v)
      if sv == nil then
        local ss = safe_tostring(v)
        ss = ss:gsub("^%s*(.-)%s*$", "%1")
        if #ss > 48 then ss = ss:sub(1, 48) end
        found[name] = ss
      else
        found[name] = sv
      end
      if #found >= 80 then break end
    end
  end

  -- One-shot read-only API/global enumeration; absent on later ticks (backend keeps it).
  local api = probe_api_surface()

  local debug_probe = {
    delay_sec_resolved = delay_sec,
    delay_sec_raw = delay_sec_raw,
    progress_resolved = tour_completion_pct,
    progress_raw = progress_raw,
    scheduled_runtime_sec = scheduled_runtime_sec,
    remaining_runtime_sec = timing.remaining_runtime_sec,
    elapsed_runtime_sec = timing.elapsed_runtime_sec,
    next_stops_resolved = next_stops,
    clock_resolved = in_game_time,
    probed_key_count = #probe_names,
    found = found,
  }
  if api ~= nil then debug_probe.api = api end

  if DEBUG_KEYS_ONCE then
    DEBUG_KEYS_ONCE = false
    pcall(function()
      if print then
        print("[VONALOR] probed OMSI delay/timetable keys: " .. tostring(#probe_names))
        local count = 0
        for k, v in pairs(found) do
          count = count + 1
          if count <= 24 then
            print("[VONALOR] " .. tostring(k) .. " = " .. tostring(v))
          end
        end
        print("[VONALOR] delay_sec_resolved=" .. tostring(delay_sec))
        print("[VONALOR] scheduled_runtime_sec=" .. tostring(scheduled_runtime_sec))
        print("[VONALOR] remaining_runtime_sec=" .. tostring(timing.remaining_runtime_sec))
        print("[VONALOR] next_stops=" .. tostring(table.concat(next_stops, " | ")))
        print("[VONALOR] clock_resolved=" .. tostring(in_game_time))
        if api ~= nil then
          print("[VONALOR] API surface probed: " .. tostring(api.probed_key_count) .. " keys")
        end
      end
    end)
  end

  local telemetry = {
    timestamp_unix = now,
    route = read_route(),
    bus_type = read_bus_type(),
    speed_kmh = tonumber(string.format("%.3f", speed_kmh)) or speed_kmh,
    speed_limit_kmh = read_speed_limit_kmh(),
    accel_mps2 = tonumber(string.format("%.4f", accel_mps2 or 0.0)) or (accel_mps2 or 0.0),
    lateral_g = lateral_g ~= nil and (tonumber(string.format("%.4f", lateral_g)) or lateral_g) or nil,
    delay_sec = delay_sec, -- seconds; positive=late, negative=early; nil when unavailable
    scheduled_runtime_sec = scheduled_runtime_sec, -- nil when unavailable (do NOT fake a runtime)
    tour_completion_pct = tour_completion_pct, -- nil when unavailable (do NOT fake 0%)
    current_stop = read_current_stop(),
    next_stops = next_stops,
    doors_open = read_doors_open(),
    electrics_ok = read_electrics_ok(),
    collision = read_collision(),
    in_game_hour = in_game_hour,
    in_game_minute = in_game_minute,
    in_game_second = in_game_second,
    in_game_time = in_game_time,
    ambient_temp_c = read_ambient_temp_c(),
    debug_probe = debug_probe,
  }

  -- update previous state for next tick
  prev_speed_mps = speed_kmh * (1000.0 / 3600.0)
  prev_time_unix = now

  return telemetry
end

-- -------------------------
-- UDP send (read-only output)
-- -------------------------
local function send_udp(payload)
  if not omsi or not omsi.send then
    return false, "omsi.send unavailable"
  end

  -- openOMSI: try (host, port, payload) first.
  local ok, err = pcall(function()
    omsi.send(UDP_HOST, UDP_PORT, payload)
  end)
  if ok then return true, nil end

  -- Fallback for environments exposing (port, payload).
  local ok2, err2 = pcall(function()
    omsi.send(UDP_PORT, payload)
  end)
  if ok2 then return true, nil end

  return false, err2 or err
end

local function tick()
  local ok, telemetry_or_err = pcall(collect_telemetry)
  if not ok then
    -- Fail-safe: send minimal packet so backend knows plugin is alive but had a read issue
    local fallback = {
      timestamp_unix = get_time_unix(),
      route = "",
      bus_type = "",
      speed_kmh = 0.0,
      speed_limit_kmh = nil,
      accel_mps2 = 0.0,
      lateral_g = nil,
      delay_sec = nil, -- unknown on error; do not fake on-time
      scheduled_runtime_sec = nil,
      tour_completion_pct = nil,
      current_stop = nil,
      next_stops = {},
      doors_open = false,
      electrics_ok = true,
      collision = false,
      in_game_hour = nil,
      in_game_minute = nil,
      in_game_second = nil,
      in_game_time = nil,
      ambient_temp_c = nil,
      debug_probe = { found = {}, api = probe_api_surface() },
      plugin_error = safe_tostring(telemetry_or_err)
    }
    local payload = encode_json(fallback)
    send_udp(payload)
    return
  end

  local payload = encode_json(telemetry_or_err)
  send_udp(payload)
end

-- -------------------------
-- Entry point
-- -------------------------
local function start()
  if not omsi or not omsi.every then
    -- Cannot schedule without omsi.every; nothing else to do in a read-only plugin.
    return
  end
  -- Run once immediately, then every 1.0s
  pcall(tick)
  omsi.every(SEND_INTERVAL_SEC, function()
    pcall(tick)
  end)
end

start()
