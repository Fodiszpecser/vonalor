import re
with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Simple brace tracking without removing anything
balance = 0
in_template = False
in_single = False
in_double = False
escaped = False
brace_positions = []

for i, ch in enumerate(code):
    if escaped:
        escaped = False
        continue
    if ch == '\\':
        escaped = True
        continue
    if in_template:
        if ch == '`':
            in_template = False
        elif ch == '$' and i + 1 < len(code) and code[i+1] == '{':
            # Skip template expression braces
            i += 2
            # We need to manually track this - just skip for now
        continue
    if in_single:
        if ch == "'":
            in_single = False
        continue
    if in_double:
        if ch == '"':
            in_double = False
        continue
    if ch == '`':
        in_template = True
        continue
    if ch == "'":
        in_single = True
    elif ch == '"':
        in_double = True
    elif ch == '{':
        balance += 1
        brace_positions.append((i, balance, 'open'))
    elif ch == '}':
        balance -= 1
        brace_positions.append((i, balance, 'close'))
        if balance < 0:
            print(f'Negative balance at char {i}')

print(f'Final balance: {balance}')
print(f'Total braces: {len(brace_positions)}')

# Find the last few brace positions
print('\nLast 20 braces:')
for pos, bal, typ in brace_positions[-20:]:
    # Show context
    start = max(0, pos-30)
    end = min(len(code), pos+30)
    context = code[start:end].replace('\n', '\\n')
    print(f'  Char {pos} (balance={bal}): {typ} ...{context}...')