import re
with open("backend/ai_client.py", "r", encoding="utf-8") as fp:
    content = fp.read()

# Fix 3: Handle edge cases - content as array with non-text parts, reasoning_content as array
# Replace the content handling section using regex
old_pattern = r"""            message = choices\[0\]\.get\("message"\) or \{\}
            content = message\.get\("content"\)
            if isinstance\(content, list\):
                parts = \[\]
                for part in content:
                    if isinstance\(part, dict\) and part\.get\("type"\) == "text":
                        parts\.append\(str\(part\.get\("text", ""\)\)\)
                    elif isinstance\(part, str\):
                        parts\.append\(part\)
                content = "\\n"\.join\(parts\)
            if content is None:
                content = ""
            if not isinstance\(content, str\):
                content = str\(content\)

            raw_for_parse = content
            # Some NIM thinking models return empty content but place the JSON in reasoning_content\.
            if not raw_for_parse\.strip\(\):
                reasoning_content = message\.get\("reasoning_content"\)
                if isinstance\(reasoning_content, str\) and reasoning_content\.strip\(\):
                    raw_for_parse = reasoning_content"""

new_content = """            message = choices[0].get("message") or {}
            content = message.get("content")
            # Handle content as array (e.g., OpenAI format with mixed parts)
            if isinstance(content, list):
                parts = []
                for part in content:
                    if isinstance(part, dict):
                        # Handle text parts
                        if part.get("type") == "text":
                            parts.append(str(part.get("text", "")))
                        # Ignore non-text parts (images, tool calls, etc.) with debug log
                        else:
                            logger.debug(f"_call: skipping non-text content part type={part.get(\"type\")}")
                    elif isinstance(part, str):
                        parts.append(part)
                    else:
                        logger.debug(f"_call: skipping unknown content part type={type(part).__name__}")
                content = "\n".join(parts)
            if content is None:
                content = ""
            if not isinstance(content, str):
                content = str(content)

            raw_for_parse = content
            # Some NIM thinking models return empty content but place the JSON in reasoning_content.
            if not raw_for_parse.strip():
                reasoning_content = message.get("reasoning_content")
                # Handle reasoning_content as array (some models return array)
                if isinstance(reasoning_content, list):
                    rc_parts = []
                    for rc in reasoning_content:
                        if isinstance(rc, dict) and rc.get("type") == "text":
                            rc_parts.append(str(rc.get("text", "")))
                        elif isinstance(rc, str):
                            rc_parts.append(rc)
                        else:
                            logger.debug(f"_call: skipping non-text reasoning_content part type={type(rc).__name__}")
                    reasoning_content = "\n".join(rc_parts)
                if isinstance(reasoning_content, str) and reasoning_content.strip():
                    raw_for_parse = reasoning_content"""

content = re.sub(old_pattern, new_content, content, flags=re.DOTALL)

with open("backend/ai_client.py", "w", encoding="utf-8") as fp:
    fp.write(content)
print("AI Fix 3 v3 applied")