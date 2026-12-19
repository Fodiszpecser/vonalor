import re

with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Remove string literals and template literals
# This is a simplified approach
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

# Now count braces
balance = 0
for i, ch in enumerate(code_no_literals):
    if ch == '{':
        balance += 1
    elif ch == '}':
        balance -= 1
        if balance < 0:
            print(f'Negative balance at position {i}')
            break

print(f'Final balance: {balance}')
if balance != 0:
    print(f'Unbalanced by {balance}')

# Find the position of imbalance
balance = 0
for i, ch in enumerate(code_no_literals):
    if ch == '{':
        balance += 1
    elif ch == '}':
        balance -= 1
    if balance < 0:
        print(f'First negative at position {i}')
        # Show context
        start = max(0, i-50)
        end = min(len(code_no_literals), i+50)
        print(repr(code_no_literals[start:end]))
        break