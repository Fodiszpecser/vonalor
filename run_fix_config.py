with open("backend/main.py", "r", encoding="utf-8") as fp:
    content = fp.read()

# Fix the config update function - need to indent the entire body under the lock
old_config = """@app.post("/api/config")
async def update_config(req: ConfigUpdateRequest) -> Dict[str, Any]:
    global config
    async with _config_lock:
        current = dict(config)
    data = req.model_dump(exclude_none=True)
    # handle masked key: empty string means keep existing
    if "nvidia_api_key" in data:
        if data["nvidia_api_key"] == "":
            data.pop("nvidia_api_key")
        else:
            current["nvidia_api_key"] = data["nvidia_api_key"]
            data.pop("nvidia_api_key", None)
    # thresholds merge
    if "thresholds" in data and isinstance(data["thresholds"], dict):
        current_thresholds = dict(current.get("thresholds") or {})
        current_thresholds.update(data["thresholds"])
        current["thresholds"] = current_thresholds
        data.pop("thresholds")
    current.update(data)
    config = save_config(current)
    _ai().update_config(config)
    _engine().update_config(config)

    # If UDP port changed, restart UDP listener
    # (Simple approach: always safe to restart)
    try:
        await _engine().stop_udp()
        await _engine().start_udp()
    except Exception:
        # if restart fails (e.g. port busy), keep running with previous state
        pass

    _log("config_updated", {"keys": list(req.model_dump(exclude_none=True).keys())})
    await _engine().broadcast_snapshot()
    return {"ok": True, "config": public_config(config)}"""

new_config = """@app.post("/api/config")
async def update_config(req: ConfigUpdateRequest) -> Dict[str, Any]:
    global config
    async with _config_lock:
        current = dict(config)
        data = req.model_dump(exclude_none=True)
        # handle masked key: empty string means keep existing
        if "nvidia_api_key" in data:
            if data["nvidia_api_key"] == "":
                data.pop("nvidia_api_key")
            else:
                current["nvidia_api_key"] = data["nvidia_api_key"]
                data.pop("nvidia_api_key", None)
        # thresholds merge
        if "thresholds" in data and isinstance(data["thresholds"], dict):
            current_thresholds = dict(current.get("thresholds") or {})
            current_thresholds.update(data["thresholds"])
            current["thresholds"] = current_thresholds
            data.pop("thresholds")
        current.update(data)
        config = save_config(current)
        _ai().update_config(config)
        _engine().update_config(config)

        # If UDP port changed, restart UDP listener
        # (Simple approach: always safe to restart)
        try:
            await _engine().stop_udp()
            await _engine().start_udp()
        except Exception:
            # if restart fails (e.g. port busy), keep running with previous state
            pass

        _log("config_updated", {"keys": list(req.model_dump(exclude_none=True).keys())})
        await _engine().broadcast_snapshot()
        return {"ok": True, "config": public_config(config)}"""

content = content.replace(old_config, new_config)

with open("backend/main.py", "w", encoding="utf-8") as fp:
    fp.write(content)
print("Config lock fix applied")