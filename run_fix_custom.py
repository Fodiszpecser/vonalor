with open("backend/main.py", "r", encoding="utf-8") as fp:
    content = fp.read()

# Fix custom-stop 409 guard
content = content.replace(
    "eng.active_warning.get(\"kind\") == \"delay_decision\"",
    "eng.active_warning.get(\"status_tag\", \"\").startswith(\"OFFLINE\")"
)

with open("backend/main.py", "w", encoding="utf-8") as fp:
    fp.write(content)
print("Custom stop fix applied")