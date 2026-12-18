import asyncio, httpx

async def test():
    async with httpx.AsyncClient(timeout=10) as c:
        print('=== COMPREHENSIVE TEST ===')
        
        # Health
        r = await c.get('http://127.0.0.1:8080/api/health')
        print('Health:', r.status_code)
        
        # State
        r = await c.get('http://127.0.0.1:8080/api/state')
        data = r.json().get('state', {})
        tel = data.get('telemetry', {})
        print('Route:', tel.get('route'))
        print('Bus:', tel.get('bus_type'))
        print('Delay:', tel.get('delay_sec'))
        print('Progress:', tel.get('tour_completion_pct'), '%')
        print('Next stops:', tel.get('next_stops'))
        print('Game time:', tel.get('in_game_time'))
        
        # Check telemetry_meta for delay severity
        meta = data.get('telemetry_meta', {})
        print('Delay severity:', meta.get('delay_severity'))
        print('Tier1 active:', meta.get('delay_tier1_active'))
        print('Tier2 armed:', meta.get('delay_tier2_armed'))
        print('Tier2 fired:', meta.get('delay_tier2_fired'))
        
        # Incidents
        print('\n=== INCIDENT GATES ===')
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
        
        # Delay gate
        r = await c.post('http://127.0.0.1:8080/api/delay/reason', json={'reason': 'TRAFFIC'})
        print('\nDelay reason:', r.status_code)
        
        # Custom stop
        r = await c.post('http://127.0.0.1:8080/api/delay/custom-stop', json={'target_stop': 'Test'})
        print('Custom stop:', r.status_code)
        
        # Warning resolve
        r = await c.post('http://127.0.0.1:8080/api/warning/resolve', json={'action': 'resolve'})
        print('Warning resolve:', r.status_code)
        
        # Shift grade
        print('\n=== SHIFT GRADE ===')
        async with httpx.AsyncClient(timeout=60) as c2:
            r = await c2.post('http://127.0.0.1:8080/api/shift/grade', json={'reason': 'test'})
            data = r.json().get('grade', {})
            print('Shift grade:', r.status_code, 'Score:', data.get('score'), 'Fallback:', data.get('fallback_used'))
        
        # Profile
        r = await c.get('http://127.0.0.1:8080/api/profile')
        print('\nProfile:', r.status_code, r.json().get('profile', {}).get('driver_name'))
        
        # Logs
        r = await c.get('http://127.0.0.1:8080/api/logs')
        print('Logs:', r.status_code, 'events:', len(r.json().get('events', [])))
        
        # Config
        r = await c.get('http://127.0.0.1:8080/api/config')
        print('Config:', r.status_code)
        
        # Debug AI
        r = await c.get('http://127.0.0.1:8080/api/debug/ai')
        print('Debug AI:', r.status_code, 'events:', len(r.json().get('events', [])))
        
        # Logbook
        r = await c.get('http://127.0.0.1:8080/api/logbook')
        print('Logbook:', r.status_code, 'entries:', len(r.json().get('entries', [])))
        
        # Root + static
        r = await c.get('http://127.0.0.1:8080/')
        print('Root:', r.status_code, 'html' if 'html' in r.headers.get('content-type', '') else 'not html')
        
        r = await c.get('http://127.0.0.1:8080/debug')
        print('Debug page:', r.status_code, 'html' if 'html' in r.headers.get('content-type', '') else 'not html')

asyncio.run(test())