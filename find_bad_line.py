import subprocess

with open('frontend/app.js', 'r', encoding='utf-8') as f:
    lines = f.readlines()

def check_syntax(line_count):
    test_content = ''.join(lines[:line_count])
    with open('test_partial.js', 'w', encoding='utf-8') as f:
        f.write(test_content)
    result = subprocess.run(['node', '--check', 'test_partial.js'], capture_output=True, text=True, timeout=5)
    return result.returncode == 0

low = 0
high = len(lines)
while low < high:
    mid = (low + high) // 2
    test_content = ''.join(lines[:mid])
    with open('test_partial.js', 'w', encoding='utf-8') as f:
        f.write(test_content)
    result = subprocess.run(['node', '--check', 'test_partial.js'], capture_output=True, text=True, timeout=5)
    if result.returncode == 0:
        low = mid + 1
    else:
        high = mid
    print('Tested', mid, 'lines:', 'OK' if result.returncode == 0 else 'FAIL')

print('Problematic line:', low)