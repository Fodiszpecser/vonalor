import re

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

raw = """{
  "status_tag": "FOLYTATJA",
  "severity": "LOW",
  "directive_title": "Keresztess\u00e9k a kaput",
  "cancels_route": false,
  "target_stop": null,
  "require_user_stop_choice": false,
  "action_button_label": "Folytat\u00e1s",
  "requires_follow_up": true,
  "follow_up_hint": "Kapcsolja ki a kapcsa mechanizmust a k\u00f6vetkez\u0151 meg\u00e1ll\u00f3n",
  "dispatch_message": "K\u00f6zpont: vettem, kapcsa hib\u00e1s. Ha a f\u00e9k \u00e9s a korm\u00e1nyz\u00e1s rendben van, folytassa a j\u00e1ratot a v\u00e9g\u00e1llom\u00e1sig, ott jelezze."
}"""

result = _extract_json_object(raw)
print('Extracted length:', len(result))
print('Extracted:', repr(result))
import json
try:
    json.loads(result)
    print('Parses OK')
except json.JSONDecodeError as e:
    print('Error:', e.msg, 'at pos', e.pos)