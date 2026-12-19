import re
with open("backend/main.py", "r", encoding="utf-8") as fp:
    content = fp.read()
# Fix 5: Add async lock to update_config endpoint
old_config = """@app.post("/api/config")
async def update_config(req: ConfigUpdateRequest) -> Dict[str, Any]:
    global config
    current = dict(config)"""
new_config = """@app.post("/api/config")
async def update_config(req: ConfigUpdateRequest) -> Dict[str, Any]:
    global config
    async with _config_lock:
        current = dict(config)"""
content = content.replace(old_config, new_config)
with open("backend/main.py", "w", encoding="utf-8") as fp:
    fp.write(content)
print("Fix 5 applied")