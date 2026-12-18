import asyncio, httpx

async def test():
    async with httpx.AsyncClient(timeout=10) as c:
        for i in range(3):
            # Clear debug log
            await c.post('http://127.0.0.1:8080/api/debug/ai/clear')
            
            # Trigger incident
            r = await c.post('http://127.0.0.1:8080/api/incident', json={
                'incident_type': 'DOOR_FAILURE', 'custom_incident': '', 'note': 'test'
            })
            
            # Check debug log
            r = await c.get('http://127.0.0.1:8080/api/debug/ai?limit=1')
            data = r.json()
            for ev in data.get('events', []):
                print('Attempt {}: Fallback={}, Reason={}'.format(i+1, ev.get('fallback_used'), ev.get('fallback_reason')))

asyncio.run(test())