import re
with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Remove template literals
code = re.sub(r'`[^`]*`', 'TEMPLATE_PLACEHOLDER', code, flags=re.DOTALL)

# Remove strings
in_single = False
in_double = False
escaped = False
result = []
for ch in code:
    if escaped:
        escaped = False
        continue
    if ch == '\\':
        escaped = True
        continue
    if in_single:
        if ch == "'":
            in_single = False
        continue
    if in_double:
        if ch == '"':
            in_double = False
        continue
    if ch == "'":
        in_single = True
    elif ch == '"':
        in_double = True
    else:
        result.append(ch)

code_no_strings = ''.join(result)

# Find where balance goes above 3 (the IIFE starts at balance 1)
balance = 0
for i, ch in enumerate(code_no_strings):
    if ch == '{':
        balance += 1
    elif ch == '}':
        balance -= 1
    if balance > 3:
        # Show context
        start = max(0, i-50)
        end = min(len(code_no_strings), i+50)
        print(f'Balance {balance} at char {i}: ...{code_no_strings[start:end]}...')
        break

# Also check for the exact position where it goes from 3 to 2 (should be IIFE close)
balance = 0
for i, ch in enumerate(code_no_strings):
    if ch == '{':
        balance += 1
    elif ch == '}':
        balance -= 1
        if balance == 2 and i > len(code_no_strings) * 0.9:
            print(f'IIFE closed at char {i}')
            break

# Track balance at each line
lines = code_no_strings.split('\n')
balance = 0
for i, line in enumerate(lines):
    for ch in line:
        if ch == '{':
            balance += 1
        elif ch == '}':
            balance -= 1
    if balance > 3:
        print(f'Line {i+1} (balance={balance}): {line.strip()[:100]}')