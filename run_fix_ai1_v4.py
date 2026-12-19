import re
with open("backend/ai_client.py", "r", encoding="utf-8") as fp:
    content = fp.read()

# Fix 1: Replace _extract_json_object with hardened version
# Find the function boundaries and replace
start_marker = "def _extract_json_object(text: str) -> str:"
end_marker = "def _strip_think_and_fences(text: str) -> str:"

start_idx = content.find(start_marker)
end_idx = content.find(end_marker)

if start_idx != -1 and end_idx != -1:
    new_func = """def _extract_json_object(text: str) -> str:
    \"\"\"Extract the first JSON object by brace depth, ignoring parentheses and string contents.
    More robust: tries multiple strategies if the primary extraction fails.
    Handles: concatenated JSON objects, thinking tokens inside JSON, markdown fences.\"\"\"
    if not text:
        return ""
    # Remove thinking tokens like (think...) or ```...``` or <reasoning>...</reasoning>
    cleaned = re.sub(r"\\\\(think.*?\\\\)", "", text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"```.*?```", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<reasoning>.*?</reasoning>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    # Strip optional markdown code fences.
    fence_match = re.search(r"```(?:json)?\\\\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    else:
        cleaned = cleaned.strip()

    # Strategy 1: Find first \'{\' and track brace depth (handles nested objects)
    start = cleaned.find("{")
    if start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\\\":
                    esc = True
                elif ch == \'\\"\':
                    in_str = False
                continue
            else:
                if ch == \'\\"\':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = cleaned[start:i + 1].strip()
                        # Validate it parses
                        try:
                            json.loads(candidate)
                            return candidate
                        except json.JSONDecodeError:
                            pass

    # Strategy 2: Find all complete JSON objects and return the first valid one
    # This handles concatenated JSON objects like {"a":1}{"b":2}
    if start != -1:
        depth = 0
        in_str = False
        esc = False
        obj_start = start
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\\\":
                    esc = True
                elif ch == \'\\"\':
                    in_str = False
                continue
            else:
                if ch == \'\\"\':
                    in_str = True
                elif ch == "{":
                    if depth == 0:
                        obj_start = i
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = cleaned[obj_start:i + 1].strip()
                        try:
                            json.loads(candidate)
                            return candidate
                        except json.JSONDecodeError:
                            pass

    # Strategy 3: Fallback - find last \'}\' and extract from first \'{\' to last \'}\'
    # This handles cases where there\'s trailing text after the JSON
    last_brace = cleaned.rfind("}")
    if start != -1 and last_brace != -1 and last_brace > start:
        candidate = cleaned[start:last_brace + 1]
        try:
            json.loads(candidate)
            return candidate.strip()
        except json.JSONDecodeError:
            pass

    # Strategy 4: Progressive truncation from the end
    if start != -1:
        for end in range(len(cleaned) - 1, start, -1):
            if cleaned[end] == "}":
                candidate = cleaned[start:end + 1]
                try:
                    json.loads(candidate)
                    return candidate.strip()
                except json.JSONDecodeError:
                    continue

    # No valid JSON found; return from first \'{\' and let json.loads decide
    return cleaned[start:].strip() if start != -1 else cleaned.strip()


def _strip_think_and_fences(text: str) -> str:"""
    # Replace the function
    content = content[:start_idx] + new_func + content[end_idx:]
    
    with open("backend/ai_client.py", "w", encoding="utf-8") as fp:
        fp.write(content)
    print("AI Fix 1 v4 applied")
else:
    print("ERROR: Could not find function boundaries")