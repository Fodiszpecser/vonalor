import re
with open("backend/main.py", "r", encoding="utf-8") as fp:
    content = fp.read()
content = content.replace("eng.active_warning.get(\"kind\") == \"delay_decision\"", "eng.active_warning.get(\"status_tag\", \"\").startswith(\"OFFLINE\")")
print("done")