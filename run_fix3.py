import re
with open("backend/main.py", "r", encoding="utf-8") as fp:
    content = fp.read()
# Fix 3: Fix /api/warning/resolve 409 inconsistency
old_resolve = """@app.post("/api/warning/resolve")
async def post_warning_resolve(req: WarningResolveRequest) -> Dict[str, Any]:
    eng = _engine()
    async with eng.lock:
        warning = eng.active_warning
        if not warning:
            # nothing to resolve; be idempotent
            return {"ok": True, "resolved": False, "message": "no_active_warning"}"""
new_resolve = """@app.post("/api/warning/resolve")
async def post_warning_resolve(req: WarningResolveRequest) -> Dict[str, Any]:
    eng = _engine()
    async with eng.lock:
        warning = eng.active_warning
        if not warning:
            # nothing to resolve; return 409 for consistency
            raise HTTPException(status_code=409, detail="no_active_warning")"""
content = content.replace(old_resolve, new_resolve)
with open("backend/main.py", "w", encoding="utf-8") as fp:
    fp.write(content)
print("Fix 3 applied")