import re
with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Simple template literal removal
code_no_templates = re.sub(r'`[^`]*`', 'TEMPLATE_PLACEHOLDER', code, flags=re.DOTALL)

# Count function declarations
funcs = re.findall(r'^(?:\s*)(?:async\s+)?function\s+\w+', code, re.MULTILINE)
print(f'Total functions in original: {len(funcs)}')

funcs2 = re.findall(r'^(?:\s*)(?:async\s+)?function\s+\w+', code_no_templates, re.MULTILINE)
print(f'Total functions after template removal: {len(funcs2)}')

# Check first few
for f in funcs2[:10]:
    print(f'  {f}')