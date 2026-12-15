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

local function read_delay_sec()
  -- OMSI delay convention varies. Spec requires: positive = late, negative = early.
  local v = read_number({
    "Delay", "delay", "Schedule_delay", "schedule_delay", "Fahrplanverspaetung",
    "fahrplan_delay", "delay_sec", "Delay_sec", "IBIS_delay", "IBIS_Delay",
    "IBIS_Late", "Late", "Verspaetung"
  })
  if v == nil then
    -- Some systems expose minutes
    local m = read_number({ "Delay_min", "delay_min", "Verspaetung_min" })
    if m ~= nil then return m * 60.0 end
    return 0.0
  end
  -- Heuristic: if variable name was minute-like we would have handled; values are assumed seconds.
  return v
end

local function read_scheduled_runtime_sec()
  local v = read_number({
    "Schedule_Runtime", "schedule_runtime", "Fahrplan_Sollzeit", "Sollfahrzeit",
    "scheduled_runtime_sec", "trip_runtime_sec", "Line_Runtime", "Tour_Runtime"
  })
  if v == nil then
    local mins = read_number({ "Schedule_Runtime_min", "scheduled_runtime_min", "Sollfahrzeit_min" })
    if mins ~= nil then return mins * 60.0 end
    return 0.0
  end
  -- Heuristic: if it looks like minutes (e.g. 45) and bus route runtime unlikely in seconds, convert.
  if v > 0 and v < 240 then
    -- ambiguous, but common OMSI exports use minutes; 45 sec runtime is nonsense.
    return v * 60.0
  end
  return v
end

local function read_tour_completion_pct()
  local v = read_number({
    "tour_completion", "Tour_Completion", "trip_progress", "Trip_Progress",
    "route_progress", "Route_Progress", "Fahrfortschritt", "progress_pct"
  })
  if v == nil then return 0.0 end
  if v >= 0 and v <= 1.0 then
    return v * 100.0
  end
  return clamp(v, 0.0, 100.0) or 0.0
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

local function read_next_stops(max_n)
  local out = {}
  -- Common OMSI/IBIS naming patterns
  local patterns = {
    "IBIS_next_busstop_name_%d",
    "IBIS_next_busstop_%d",
    "Next_Busstop_Name_%d",
    "next_stop_%d",
    "nextStop%d",
    "Haltestelle_next_%d",
  }
  for i = 1, max_n do
    local found = nil
    for _, pat in ipairs(patterns) do
      local name = string.format(pat, i)
      local v = read_string({ name })
      if v and v ~= "" then
        found = v
        break
      end
    end
    -- Some setups use 0-based or different offset for second/third
    if not found and i == 1 then
      found = read_string({ "IBIS_next_busstop_name", "IBIS_next_busstop", "next_stop", "NextStop" })
    end
    if found then
      out[#out + 1] = found
    else
      out[#out + 1] = nil
    end
  end

  -- Compact: keep nils out but preserve order by only including found items up to first gap? 
  -- Spec says "array of up to 3 strings" so return only actual strings.
  local compact = {}
  for i = 1, #out do
    if out[i] ~= nil and out[i] ~= "" then
      compact[#compact + 1] = out[i]
    end
  end
  -- If none found via indexed vars, try a single delimited string
  if #compact == 0 then
    local joined = read_string({ "IBIS_next_stops", "next_stops" })
    if joined then
      for part in string.gmatch(joined, "([^|,;]+)") do
        local p = part:gsub("^%s*(.-)%s*$", "%1")
        if p ~= "" then
          compact[#compact + 1] = p
          if #compact >= max_n then break end
        end
      end
    end
  end
  return compact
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

local function read_in_game_hour()
  local v = read_number({ "Time_Hour", "time_hour", "hour", "Hour" })
  if v ~= nil then
    v = math.floor(v)
    if v >= 0 and v <= 23 then return v end
  end

  -- Native openOMSI world time fallback (read-only): seconds in day.
  local okTime, t = pcall(function()
    if omsi and omsi.world and omsi.world.time then
      return omsi.world.time()
    end
    return nil
  end)
  if okTime then
    local n = safe_number(t)
    if n ~= nil then
      local hour = math.floor((n % 86400) / 3600)
      if hour >= 0 and hour <= 23 then return hour end
    end
  end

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

  local telemetry = {
    timestamp_unix = now,
    route = read_route(),
    bus_type = read_bus_type(),
    speed_kmh = tonumber(string.format("%.3f", speed_kmh)) or speed_kmh,
    speed_limit_kmh = read_speed_limit_kmh(),
    accel_mps2 = tonumber(string.format("%.4f", accel_mps2 or 0.0)) or (accel_mps2 or 0.0),
    lateral_g = lateral_g ~= nil and (tonumber(string.format("%.4f", lateral_g)) or lateral_g) or nil,
    delay_sec = tonumber(string.format("%.2f", read_delay_sec() or 0.0)) or 0.0,
    scheduled_runtime_sec = tonumber(string.format("%.1f", read_scheduled_runtime_sec() or 0.0)) or 0.0,
    tour_completion_pct = tonumber(string.format("%.2f", read_tour_completion_pct() or 0.0)) or 0.0,
    current_stop = read_current_stop(),
    next_stops = read_next_stops(3),
    doors_open = read_doors_open(),
    electrics_ok = read_electrics_ok(),
    collision = read_collision(),
    in_game_hour = read_in_game_hour(),
    ambient_temp_c = read_ambient_temp_c(),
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
      delay_sec = 0.0,
      scheduled_runtime_sec = 0.0,
      tour_completion_pct = 0.0,
      current_stop = nil,
      next_stops = {},
      doors_open = false,
      electrics_ok = true,
      collision = false,
      in_game_hour = nil,
      ambient_temp_c = nil,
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
