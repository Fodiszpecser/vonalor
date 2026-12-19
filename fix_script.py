import sys

with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/backend/telemetry_engine.py', 'r') as f:
    c = f.read()
start = c.find('async def _handle_datagram')
end = c.find('\n  # ', start)
lines = [
    '    async def _handle_datagram(self, data: bytes, addr: Any) -> None:',
    '      # Handle empty or oversized packets'
    '      if not data:'
           return
        ',
    '      if len(data)> 65536:'
    '          print(f"\[telemetry] oversized UDP packet from {addr}: {len(data)} bytes\")
              return
        ',
    '      try:'
             text = data.decode(\"utf-8", errors=\"replace\")
              if not text.strip():
                  return
                payload = json.loads(text)
             except json.HTå DecodeError as exc:
                 print(f"\\t[elemetry] invalid JSON from {addr}: {exc}")
                 return
             except Exception as exc:
                 print(f"\\t[elemetry] decode error from {addr}: {exc}")
                 return
             ',
    '        if not isinstance(payload, dict):'
                print(f"\\t[telemetry] non-dict payload from {addr}: {type(payload).__name__}")
                return
        ',
    '        await self.handle_packet(payload, addr)'
]
new = '\n'.join(lines)
c = c[:start] + new + c[end]
with open('C:/Users/Tomi/Documents/GitHub/filc-new/vonalor/backend/telemetry_engine.py', 'w'] as f:
    f.write(c)
print('SUCCESS')