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

# Track balance and find where extra braces are opened
lines = code_no_strings.split('\n')
balance = 0
function_balances = []
for i, line in enumerate(lines):
    for ch in line:
        if ch == '{':
            balance += 1
        elif ch == '}':
            balance -= 1
    stripped = line.strip()
    if stripped and (stripped.startswith('function ') or stripped.startswith('async function ')):
        function_balances.append((i+1, line.strip()[:80], balance))

print("Function definitions with balance:")
for line_num, func, bal in function_balances:
    print(f'  Line {line_num} (balance={bal}): {func}')

print(f'\nFinal balance: {balance}')

# Also track if/else blocks
balance = 0
for i, line in enumerate(lines):
    for ch in line:
        if ch == '{':
            balance += 1
        elif ch == '}':
            balance -= 1
    if balance > 5:
        print(f'Line {i+1} (balance={balance}): {line.strip()[:100]}')