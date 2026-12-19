import re

with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Remove string literals and template literals
def remove_literals(code):
    result = []
    i = 0
    in_single = False
    in_double = False
    in_template = False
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
            
        if in_template:
            if ch == '`':
                in_template = False
            elif ch == '$' and i + 1 < len(code) and code[i+1] == '{':
                # Skip template expression
                i += 2
                brace_count = 1
                while i < len(code) and brace_count > 0:
                    if code[i] == '{':
                        brace_count += 1
                    elif code[i] == '}':
                        brace_count -= 1
                    i += 1
                continue
            i += 1
            continue
            
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == '`':
            in_template = True
        else:
            result.append(ch)
        i += 1
    
    return ''.join(result)

code_no_literals = remove_literals(code)

# Track balance at each line
lines = code_no_literals.split('\n')
balance = 0
for i, line in enumerate(lines):
    for ch in line:
        if ch == '{':
            balance += 1
        elif ch == '}':
            balance -= 1
    if balance > 5 or balance < 0:
        print(f'Line {i+1} (balance={balance}): {line.strip()[:100]}')

print(f'Final balance: {balance}')