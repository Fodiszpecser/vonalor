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

# Count braces
balance = 0
for i, ch in enumerate(code_no_strings):
    if ch == '{':
        balance += 1
    elif ch == '}':
        balance -= 1
        if balance < 0:
            print(f'Negative balance at char {i}')
            break

print(f'Final balance: {balance}')
if balance != 0:
    print(f'Unbalanced by {balance} brace(s)')