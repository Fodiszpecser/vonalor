with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Track brackets
stack = []
pairs = {'(': ')', '[': ']', '{': '}'}
in_string = False
string_char = None
escaped = False
in_regex = False
regex_escaped = False

for i, ch in enumerate(code):
    if in_regex:
        if regex_escaped:
            regex_escaped = False
        elif ch == '\\':
            regex_escaped = True
        elif ch == '/':
            in_regex = False
        continue
    if in_string:
        if escaped:
            escaped = False
        elif ch == '\\':
            escaped = True
        elif ch == string_char:
            in_string = False
        continue
    if ch in '"\'':
        in_string = True
        string_char = ch
        continue
    if ch == '/' and i > 0 and code[i-1] not in ' \t\n\r({[,:;?=|&!^~>':
        # Heuristic for regex start
        in_regex = True
        continue
    if ch in pairs:
        stack.append((ch, i))
    elif ch in pairs.values():
        if not stack:
            print(f'Unmatched closing {ch} at position {i}')
            break
        open_ch, open_pos = stack.pop()
        if pairs[open_ch] != ch:
            print(f'Mismatch: {open_ch} at {open_pos} closed by {ch} at {i}')
            break

if stack:
    print(f'Unclosed brackets: {stack[-5:]}')
else:
    print('All brackets balanced')