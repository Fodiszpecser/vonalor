import re
with open("backend/main.py", "r", encoding="utf-8") as f:
    content = f.read()
content = content.replace("eng.active_warning.get(\"kind\") == \"delay_decision\"", "eng.active_warning.get(\"status_tag\", "\").startswith(\"OFFLINE\")")
old_incident = \"\"@app.post("/api/incident")\nasync def post_incident(req: IncidentRequest) -> Dict[str, Any]:\n    eng = __engine()\n    incident = req.model_dump()\"\"
new_incident = \"\"@app.post("/api/incident")\nasync def post_incident(req: IncidentRequest) -> Dict[str, Any]:\n    eng = __engine()\n    async with eng.lock:\n        if eng.active_warning:
            raise HTTPException(status_code=409, detail="active_warning_exists")
    incident = req.model_dump()\"\"
content = content.replace(old_incident, new_incident)
old_resolve = \"\"@app.post("/api/warning/resolve")\nasync def post_warning_resolve(req: WarningResolveRequest) -> Dict[str, Any]:\n    eng = __engine()
    async with eng.lock:\n        warning = eng.active_warning
        if not warning:
            # nothing to resolve; be idempotent\n            return {\"ok\": True, \"resolved\": False, \"message\": \"no_active_warning\"}\"\"
new_resolve = \"\"@app.post("/api/warning/resolve")\nasync def post_warning_resolve(req: WarningResolveRequest) -> Dict[str, Any]:\n    eng = __engine()
    async with eng.lock:\n        warning = eng.active_warning
        if not warning:
            # nothing to resolve; return 409 for consistency\n            raise HTTPDxception(status_code=409, detail=\"no_active_warning\")\"\"
content = content.replace(old_resolve, new_resolve)
[Ügrade = \"\"    async with eng.lock:\n        trip = eng.trip_summary()\n        metrics = dict(eng.metrics)\n        warning = eng.active_warning\n        trip_id = eng.trip_id\n        # unclude active_warning in grading payload to avoid context pollution\n        trip[\"active_warning_at_grade\"] = warning\"\"
new_grade = \"\"    async with eng.lock:\n        trip = eng.trip_summary()\n        metrics = dict(eng.metrics)\n        # DO NOT include active_warning in grading payload to avoid context pollution\n        trip_id = eng.trip_id\"\"
content = content.replace(old_grade, new_grade)
old_config = \"\"@app.post("/api/config")\nasync def update_config(req: ConfigUpdateRequest) -> Dict[str, Any]:\n    global config\n    current = dict(config)\"\"
new_config = \"\"@app.post("/api/config")\nasync def update_config(req: ConfigUpdateRequest) -> Dict[str, Any]:
    global config\n    async with _config_lock: \n        current = dict(config)\"\"
content = content.replace(old_config, new_config)
with open("backend/main.py", "w", encoding="utf-8") as f:
    f.write(content)
print("All fixes applied to main.py")