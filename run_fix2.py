import re
with open("backend/main.py", "r", encoding="utf-8") as fp:
    content = fp.read()
# Fix 2: Add 409 guard to /api/incident
old_incident = """@app.post("/api/incident")
async def post_incident(req: IncidentRequest) -> Dict[str, Any]:
    eng = _engine()
    incident = req.model_dump()"""
new_incident = """@app.post("/api/incident")
async def post_incident(req: IncidentRequest) -> Dict[str, Any]:
    eng = _engine()
    async with eng.lock:
        if eng.active_warning:
            raise HTTPException(status_code=409, detail="active_warning_exists")
    incident = req.model_dump()"""
content = content.replace(old_incident, new_incident)
with open("backend/main.py", "w", encoding="utf-8") as fp:
    fp.write(content)
print("Fix 2 applied")