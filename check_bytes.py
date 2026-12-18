with open('frontend/app.js', 'rb') as f:
    content = f.read()

# Check the exact bytes of the closing
last_line = content.splitlines()[-1]
print('Last line:', repr(last_line))
print('Last line hex:', last_line.hex())

# Check the exact bytes of the closing
last_10 = content[-20:]
for i, b in enumerate(last_10):
    print(f'  [{i}] = 0x{b:02x} ({chr(b) if 32 <= b < 127 else "?"})')