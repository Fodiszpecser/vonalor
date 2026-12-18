import json
from backend.ai_client import _extract_json_object

# Test with the exact raw response from debug log
raw = """{
  "status_tag": "FOLYTATJA",
  "severity": "MEDIUM",
  "directive_title": "Ajt\u00f3 z\u00e1r\u00e1s ellen\u0151rz\u00e9se",
  "cancels_route": false,
  "target_stop": null,
  "require_user_stop_choice": false,
  "action_button_label": "Folytat\u00e1s",
  "requires_follow_up": true,
  "follow_up_hint": "K\u00f6vetkez\u0151 meg\u00e1ll\u00f3n\u00e1l ellen\u0151rizze az \u00f6sszes ajt\u00f3 z\u00e1r\u00e1s\u00e1t \u00e9s a biztons\u00e1gi kapcsol\u00f3k \u00e1llapot\u00e1t",
  "dispatch_message": "K\u00f6zpont: vettem az ajt\u00f3hiba jelez\u00e9st. Ha az \u00f6sszes ajt\u00f3 biztons\u00e1gosan z\u00e1r\u00e1dik \u00e9s a z\u00e1r\u00e1s\u00e9rz\u00e9kel\u0151k nem jeleznek hib\u00e1t, folytassa a j\u00e1ratot a v\u00e9g\u00e1llom\u00e1sig. A k\u00f6vetkez\u0151 meg\u00e1ll\u00f3n\u00e1l ellen\u0151rizze le a z\u00e1r\u00e1sokat, a v\u00e9g\u00e1llom\u00e1son jelezze a pontos hibak\u00f6dot."
}"""

print('Raw length:', len(raw))
print('Char 90-110:', repr(raw[90:110]))

result = _extract_json_object(raw)
print('Extracted length:', len(result))
print('Extracted:', repr(result))

try:
    parsed = json.loads(result)
    print('Parses OK:', parsed.keys())
except json.JSONDecodeError as e:
    print('Error:', e.msg, 'at pos', e.pos)
    print('Context:', repr(result[max(0,e.pos-10):e.pos+10]))