import re
with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app.js', 'r', encoding='utf-8') as f:
    code = f.read()

# Replace template literals with placeholders
code_no_templates = re.sub(r'`[^`]*`', 'TEMPLATE_PLACEHOLDER', code, flags=re.DOTALL)

with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/frontend/app_no_templates2.js', 'w', encoding='utf-8') as f:
    f.write(code_no_templates)
print('Done')