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

# Track balance at function boundaries
lines = code_no_literals.split('\n')
balance = 0
function_starts = []
for i, line in enumerate(lines):
    for ch in line:
        if ch == '{':
            balance += 1
        elif ch == '}':
            balance -= 1
    stripped = line.strip()
    if (stripped.startswith('function ') or stripped.startswith('async function ')) and not stripped.startswith('//'):
        # Record balance at function start
        function_starts.append((i+1, line.strip()[:80], balance))

print("Function starts with balance:")
for line_num, func, bal in function_starts:
    print(f'  Line {line_num} (balance={bal}): {func}')

# Also check final if/else
print(f'\nFinal balance: {balance}')