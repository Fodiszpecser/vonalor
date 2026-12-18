import asyncio
import httpx
import json
import re
import time

def _extract_json_object(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"\(think.*?\)", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    start = cleaned.find("{")
    if start == -1:
        return cleaned.strip()

    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return cleaned[start:i + 1].strip()
    return cleaned[start:].strip()

async def test():
    async with httpx.AsyncClient(timeout=30) as client:
        # Test direct API call to NVIDIA
        api_key = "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"
        base_url = "https://integrate.api.nvidia.com/v1"
        url = f"{base_url}/chat/completions"
        
        body = {
            "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
            "stream": False,
            "messages": [
                {"role": "system", "content": "Test system prompt"},
                {"role": "user", "content": "Test user prompt"},
            ],
            "max_tokens": 2048,
            "temperature": 0.35,
        }
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        
        try:
            resp = await client.post(url, headers=headers, json=body)
            print('Status:', resp.status_code)
            if resp.status_code != 200:
                print('Error response:', resp.text[:500])
                return
            
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                print('No choices')
                return
            
            message = choices[0].get("message") or {}
            content = message.get("content")
            
            print('Content type:', type(content))
            print('Content:', repr(content[:200]) if content else 'None')
            
            if isinstance(content, list):
                parts = []
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        parts.append(str(part.get("text", "")))
                    elif isinstance(part, str):
                        parts.append(part)
                content = "\n".join(parts)
            
            raw_for_parse = content
            if not raw_for_parse.strip():
                reasoning_content = message.get("reasoning_content")
                if isinstance(reasoning_content, str) and reasoning_content.strip():
                    raw_for_parse = reasoning_content
            
            if not raw_for_parse.strip():
                print('Invalid content')
                return
            
            print('Raw for parse:', repr(raw_for_parse[:200]))
            
            cleaned = _extract_json_object(raw_for_parse)
            print('Cleaned:', repr(cleaned[:200]))
            
            try:
                parsed = json.loads(cleaned)
                print('Parsed OK:', parsed.keys())
            except json.JSONDecodeError as e:
                print('JSON Error:', e.msg, 'at pos', e.pos)
                print('Context:', repr(cleaned[max(0,e.pos-10):e.pos+10]))
                
        except Exception as e:
            print('Error:', e)

asyncio.run(test())