import re
with open("backend/main.py", "r", encoding="utf-8") as fp:
    content = fp.read()
# Fix 4: Remove active_warning_at_grade leak
old_grade = """    async with eng.lock:
        trip = eng.trip_summary()
        metrics = dict(eng.metrics)
        warning = eng.active_warning
        trip_id = eng.trip_id
        # include active warning in summary for grading context
        trip["active_warning_at_grade"] = warning"""
new_grade = """    async with eng.lock:
        trip = eng.trip_summary()
        metrics = dict(eng.metrics)
        # Do NOT include active_warning in grading payload to avoid context pollution
        trip_id = eng.trip_id"""
content = content.replace(old_grade, new_grade)
with open("backend/main.py", "w", encoding="utf-8") as fp:
    fp.write(content)
print("Fix 4 applied")