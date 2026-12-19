import os
import re
for root, dirs, files in os.walk('.'):
    # Skip .venv and __pycache__ directories
    dirs[:] = [d for d in dirs if d not in ('.venv', '__pycache__')]
    for f in files:
        if f.endswith(('.py', '.js', '.json', '.lua')):
            path = os.path.join(root, f)
            try:
                with open(path, 'r', encoding='utf-8') as fp:
                    content = fp.read()
                    if re.search(r'(api[_-]?key|secret|password|token)\s*[:=]\s*[\'"][^\'"]{8,}', content, re.I):
                        if 'test' not in path.lower() and 'PASTE' not in content and 'YOUR_KEY' not in content:
                            print('Potential secret in:', path)
            except:
                pass