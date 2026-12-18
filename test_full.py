import asyncio, httpx

async def test():
    async with httpx.AsyncClient(timeout=10) as c:
        print('=== ALL INCIDENT TYPES ===')
        for inc in ['BREAKDOWN', 'DOOR_FAILURE', 'ELECTRONICS_FAILURE', 'CRASH', 'ROUTE_CLOSED']:
            await c.post('http://127.0.0.1:8080/api/debug/ai/clear')
            r = await c.post('http://127.0.0.1:8080/api/incident', json={
                'incident_type': inc, 'custom_incident': '', 'note': 'test'
            })
            data = r.json().get('decision', {})
            tag = data.get('status_tag')
            fb = data.get('fallback_used')
            sev = data.get('severity')
            print(inc + ': ' + str(tag) + ' | Fallback: ' + str(fb) + ' | Severity: ' + str(sev))
        
        print('\n=== DELAY GATE (should 409) ===')
        r = await c.post('http://127.0.0.1:8080/api/delay/reason', json={'reason': 'TRAFFIC'})
        print('Delay reason:', r.status_code)
        
        print('\n=== CUSTOM STOP (should 409) ===')
        r = await c.post('http://127.0.0.1:8080/api/delay/custom-stop', json={'target_stop': 'Test'})
        print('Custom stop:', r.status_code)
        
        print('\n=== WARNING RESOLVE ===')
        r = await c.post('http://127.0.0.1:8080/api/warning/resolve', json={'action': 'resolve'})
        print('Warning resolve:', r.status_code)
        
        print('\n=== SHIFT GRADE ===')
        r = await c.post('http://127.0.0.1:8080/api/shift/grade', json={'reason': 'test'})
        data = r.json().get('grade', {})
        score = data.get('score')
        fb = data.get('fallback_used')
        print('Shift grade:', r.status_code, 'Score:', score, 'Fallback:', fb)

asyncio.run(test())