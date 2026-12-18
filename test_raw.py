import json

raw = """{
  "status_tag": "FOLYTATJA",
  "severity": "LOW",
  "directive_title": "Folytassa j\u00e1ratot",
  "cancels_route": false,
  "target_stop": null,
  "require_user_stop_choice": false,
  "action_button_label": "Folytat\u00e1s",
  "requires_follow_up": false,
  "follow_up_hint": null,
  "dispatch_message": "K\u00f6zpont: vettem, nem priorit\u00e1s. Ha a f\u00e9k \u00e9s a korm\u00e1nyz\u00e1s rendben van, folytassa a j\u00e1ratot a v\u00e9g\u00e1llom\u00e1sig, ott jelezze."
}"""

print('Length:', len(raw))
print('Char 90-110:', repr(raw[90:110]))

try:
    parsed = json.loads(raw)
    print('Parses OK:', parsed.keys())
except json.JSONDecodeError as e:
    print('Error:', e.msg, 'at pos', e.pos)
    print('Context:', repr(raw[max(0,e.pos-10):e.pos+10]))