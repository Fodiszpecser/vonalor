import re
import json

def _extract_json_object(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"\(think.*?\)", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    start = cleaned.find("{")
    if start == -1:
        return cleaned.strip()

    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return cleaned[start:i + 1].strip()
    return cleaned[start:].strip()

# Raw AI response from debug log #1
raw = """{
  "status_tag": "RÖVIDÍTÉS",
  "severity": "HIGH",
  "directive_title": "Válogasson rövid forgalmat",
  "cancels_route": true,
  "target_stop": "Varju utca",
  "require_user_stop_choice": false,
  "action_button_label": "Rövid forgalom",
  "requires_follow_up": true,
  "follow_up_hint": "Fék és kormányzás teszt a következő megállóban",
  "dispatch_message": "Központ: a késés nem hozható be. A(z) Varju utca megállóig közlekedik, ott utasleszállítás után forduljon vissza."
}"""

print('Raw length:', len(raw))
print('Char 90-110:', repr(raw[90:110]))

result = _extract_json_object(raw)
print('Extracted length:', len(result))
print('Extracted:', repr(result))

try:
    json.loads(result)
    print('Parses OK')
except json.JSONDecodeError as e:
    print('Error:', e.msg, 'at pos', e.pos)
    print('Context:', repr(result[max(0,e.pos-10):e.pos+10]))