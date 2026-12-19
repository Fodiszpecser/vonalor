import re

with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Remove template literals
code_no_templates = re.sub(r'`[^`]*`', 'TEMPLATE_PLACEHOLDER', code, flags=re.DOTALL)

# Remove string literals
def remove_strings(code):
    result = []
    i = 0
    in_single = False
    in_double = False
    escaped = False
    
    while i < len(code):
        ch = code[i]
        
        if escaped:
            escaped = False
            i += 1
            continue
            
        if ch == '\\':
            escaped = True
            i += 1
            continue
            
        if in_single:
            if ch == "'":
                in_single = False
            i += 1
            continue
            
        if in_double:
            if ch == '"':
                in_double = False
            i += 1
            continue
            
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        else:
            result.append(ch)
        i += 1
    
    return ''.join(result)

code_no_literals = remove_strings(code_no_templates)

# Track balance at each line
lines = code_no_literals.split('\n')
balance = 0
for i, line in enumerate(lines):
    for ch in line:
        if ch == '{':
            balance += 1
        elif ch == '}':
            balance -= 1
    stripped = line.strip()
    if (stripped.startswith('function ') or stripped.startswith('async function ')) and not stripped.startswith('//'):
        print(f'Line {i+1} (balance={balance}): {line.strip()[:80]}')

print(f'\nFinal balance: {balance}')