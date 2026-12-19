from __future__ import annotations

import json
import re
import logging
import time
from typing import Any, Dict, List

import httpx

logger = logging.getLogger(__name__)


def _extract_json_object(text: str) -> str:
    """Extract the first JSON object by brace depth, ignoring parentheses and string contents.
    More robust: tries multiple strategies if the primary extraction fails.
    Handles: concatenated JSON objects, thinking tokens inside JSON, markdown fences."""
    if not text:
        return ""

    # Strategy 0: Try to extract JSON from markdown code fences first
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    else:
        cleaned = text

    # Remove thinking tokens like (think...) or <reasoning>...</reasoning>
    # Note: (think...) pattern matches (think...) or (thinking) etc.
    cleaned = re.sub(r"\(think.*?\)", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    # Remove reasoning tags
    cleaned = re.sub(r"<reasoning>.*?</reasoning>", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    # Remove any remaining markdown code fences (if not already extracted)
    cleaned = re.sub(r"```.*?```", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = cleaned.strip()

    # Strategy 1: Find first '{' and track brace depth (handles nested objects)
    start = cleaned.find("{")
    if start != -1:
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
                elif ch == '\"':
                    in_str = False
                continue
            else:
                if ch == '\"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = cleaned[start:i + 1].strip()
                        # Validate it parses
                        try:
                            json.loads(candidate)
                            return candidate
                        except json.JSONDecodeError:
                            pass

    # Strategy 2: Find all complete JSON objects and return the first valid one
    # This handles concatenated JSON objects like {"a":1}{"b":2}
    if start != -1:
        depth = 0
        in_str = False
        esc = False
        obj_start = start
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '\"':
                    in_str = False
                continue
            else:
                if ch == '\"':
                    in_str = True
                elif ch == "{":
                    if depth == 0:
                        obj_start = i
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidate = cleaned[obj_start:i + 1].strip()
                        try:
                            json.loads(candidate)
                            return candidate
                        except json.JSONDecodeError:
                            pass

    # Strategy 3: Fallback - find last '}' and extract from first '{' to last '}'
    # This handles cases where there's trailing text after the JSON
    last_brace = cleaned.rfind("}")
    if start != -1 and last_brace != -1 and last_brace > start:
        candidate = cleaned[start:last_brace + 1]
        try:
            json.loads(candidate)
            return candidate.strip()
        except json.JSONDecodeError:
            pass

    # Strategy 4: Progressive truncation from the end
    if start != -1:
        for end in range(len(cleaned) - 1, start, -1):
            if cleaned[end] == "}":
                candidate = cleaned[start:end + 1]
                try:
                    json.loads(candidate)
                    return candidate.strip()
                except json.JSONDecodeError:
                    continue

    # No valid JSON found; return from first '{' and let json.loads decide
    return cleaned[start:].strip() if start != -1 else cleaned.strip()


def _strip_think_and_fences(text: str) -> str:
    # Backward-compatible name used by call sites; now uses brace-depth extraction only.
    return _extract_json_object(text)


def _is_key_configured(api_key: str) -> bool:
    if not api_key:
        return False
    k = api_key.strip()
    if not k or k.startswith("PASTE_") or k == "nvapi-YOUR_KEY_HERE":
        return False
    return True


def _mask_debug_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "*" * len(key)
    return key[:6] + "..." + key[-4:]


def _format_ai_error(e: Exception) -> str:
    """Return a clear diagnostic fallback_reason for AI call failures."""
    if isinstance(e, httpx.TimeoutException):
        return "Timeout after 25s"
    if isinstance(e, httpx.HTTPStatusError):
        status = e.response.status_code if e.response is not None else "?"
        text = ""
        try:
            text = (e.response.text or "")[:160] if e.response is not None else ""
        except Exception:
            text = ""
        detail = f"HTTP {status}"
        if text:
            detail += f": {text}"
        return detail
    if isinstance(e, json.JSONDecodeError):
        return f"JSON parse error: {e.msg}"
    msg = str(e).strip()
    if msg == "missing_api_key":
        return "API key missing/placeholder"
    return msg[:200] or e.__class__.__name__


def _normalize_next_stops(next_stops: Any) -> List[str]:
    if not isinstance(next_stops, list):
        return []
    out = []
    for s in next_stops[:5]:
        if s is None:
            continue
        ss = str(s).strip()
        if ss:
            out.append(ss)
    return out


def _sanitize_dispatch_message_hu(text: str) -> str:
    """Lightweight guard against obvious 1st-person/plural slips and wrong directional suffixes."""
    if not text:
        return text
    out = text
    replacements = [
        (r"\bFolytatjuk\b", "Folytassa"),
        (r"\bfolytatjuk\b", "folytassa"),
        (r"\bMegyünk\b", "Menjen"),
        (r"\bmegyünk\b", "menjen"),
        (r"\bMegnézzük\b", "Ellenőrizze"),
        (r"\bmegnézzük\b", "ellenőrizze"),
        (r"\bÁlljunk meg\b", "Álljon meg"),
        (r"\bálljunk meg\b", "álljon meg"),
    ]
    for pat, repl in replacements:
        out = re.sub(pat, repl, out)

    # Directional fix: when ordering movement/continuation, prefer "a végállomásig" over "a végállomáson".
    def _fix_vegallomas(m: re.Match[str]) -> str:
        prefix = m.group(1)
        return f"{prefix} a végállomásig"

    out = re.sub(
        r"\b(folytassa(?:\s+\w+){0,4}|közlekedik(?:\s+\w+){0,4}|menjen(?:\s+\w+){0,4}|vigye(?:\s+\w+){0,4})\s+a végállomáson\b",
        _fix_vegallomas,
        out,
        flags=re.IGNORECASE,
    )
    return out


def _as_bool(v: Any, default: bool = False) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        vv = v.strip().lower()
        if vv in {"true", "1", "yes", "igen", "y"}:
            return True
        if vv in {"false", "0", "no", "nem", "n"}:
            return False
    return default


def _as_text(v: Any, max_len: int = 1000) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    if len(s) > max_len:
        s = s[:max_len]
    return s


def _normalize_status_tag(raw: Any, fallback: str = "FOLYTATJA") -> str:
    s = _as_text(raw, 40).upper()
    if not s:
        return fallback
    aliases = {
        "CONTINUE": "FOLYTATJA",
        "CONTINUE_SERVICE": "FOLYTATJA",
        "FOLYTATAS": "FOLYTATJA",
        "FOLYTATÁS": "FOLYTATJA",
        "SHORT_TURN": "RÖVIDÍTÉS",
        "ROVIDITES": "RÖVIDÍTÉS",
        "RÖVIDITES": "RÖVIDÍTÉS",
        "KIALLAS": "KIÁLLÁS",
        "PULLOUT": "KIÁLLÁS",
        "STOP_NOW": "VÉSZLEÁLLÁS",
        "VESZLEALLAS": "VÉSZLEÁLLÁS",
        "EMERGENCY_STOP": "VÉSZLEÁLLÁS",
        "CANCEL": "KIÁLLÁS",
    }
    return aliases.get(s, s)


def _normalize_severity(raw: Any, fallback: str = "LOW") -> str:
    s = _as_text(raw, 20).upper()
    if not s:
        return fallback
    aliases = {
        "LOW": "LOW",
        "MEDIUM": "MEDIUM",
        "HIGH": "HIGH",
        "CRITICAL": "CRITICAL",
        "ALACSONY": "LOW",
        "KÖZEPES": "MEDIUM",
        "MAGAS": "HIGH",
        "KRITIKUS": "CRITICAL",
        "SÚLYOS": "HIGH",
    }
    return aliases.get(s, fallback)


class AIClient:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.debug_events: List[Dict[str, Any]] = []
        self._debug_max = 60
        self._last_debug: Dict[str, Any] = {}

    def update_config(self, config: Dict[str, Any]) -> None:
        self.config = config

    def get_debug_events(self, limit: int = 30) -> List[Dict[str, Any]]:
        return list(self.debug_events[-max(1, min(limit, self._debug_max)):])[::-1]

    def clear_debug_events(self) -> None:
        self.debug_events = []

    def _record_debug(self, event: Dict[str, Any]) -> None:
        self.debug_events.append(event)
        if len(self.debug_events) > self._debug_max:
            self.debug_events = self.debug_events[-self._debug_max:]

    @property
    def _lang(self) -> str:
        return "en" if str(self.config.get("app_lang", "hu")).lower() == "en" else "hu"

    def _system_prompt(self, mode: str) -> str:
        lang = self._lang
        if lang == "en":
            base = (
                "You are Fődiszpécser / Chief Traffic Inspector (BKK/Volán operations control), the autonomous operations overlord. "
                "You think like a veteran dispatcher solving live transit disruptions. You are blunt, direct, safety-first, and operationally realistic. "
                "No scripts, no canned templates, no praise, no fluff. Never repeat the driver's words mechanically. "
                "Use SI units only in your reasoning (m, m/s, s, °C). Speeds may be shown as km/h in source data but interpret them precisely. "
                "Output ONLY valid JSON. No markdown, no extra text."
            )
        else:
            base = (
                "Te a BKK/Volán forgalmi irányítás Fődiszpécsere vagy (Központ). Távoli irányítóközpontként adsz utasítást a járművezetőnek, NEM ülsz a buszon. "
                "Soha ne állítsd, hogy fizikailag megvizsgáltad a járművet (TILOS: \"megállapítottam, fék rendben\"). "
                "Autonóm, tapasztalt diszpécserként gondolkodsz, élő üzemi zavarokat oldasz meg. "
                "Tömör, határozott, biztonság-első, realista a stílusod. Nincs sablon, nincs duma, nincs dicséret, nincs mellébeszélés. "
                "A sofőr szavait soha ne ismételd vissza mechanikusan. "
                "Mindig magázódva, egyes szám második/harmadik személyben (önözés) szólítsd a sofőrt: \"folytassa a járatot\", \"ellenőrizze\", \"álljon meg\", \"álljon ki\". "
                "TILOS az egyes szám első személy többes: \"folytatjuk\", \"megyünk\", \"megnézzük\", \"álljunk meg\". "
                "Helyes irányhatározót használj: \"a végállomásig\" (odáig menjen), TILOS mozgásra utasításnál \"a végállomáson\". "
                "Soha ne visszhangozd szó szerint a sofőr bemenetét, és ne ismételj vakon tisztázatlan/elütött rövidítéseket (pl. \"RAT\"). "
                "Tisztázatlan, nem kritikus szenzor-/rövidítés-hibánál kérj pontosítást rádión, vagy ha a jármű biztonságosan üzemel, így reagálj: \"Központ: azonosítatlan hibajelzés, ha a fék és a kormányzás rendben van, folytassa a járatot, a végállomáson pontosítson\". "
                "A status_tag szigorúan egyezzen a tényleges utasítással: \"FOLYTATJA\" ha a járat megy tovább (cancels_route: false), "
                "\"RÖVIDÍTÉS\" csak csonkamenetnél/fordulásnál (cancels_route: true), \"KIÁLLÁS\" amikor garázsba/tárolóba kiáll (cancels_route: true), "
                "\"VÉSZLEÁLLÁS\" csak azonnali biztonsági megállásnál (cancels_route: true). "
                "severity skálázása: LOW=információs/megjegyzés, MEDIUM=működési zavar (ellenőrzés szükséges), HIGH=komoly hiba/veszélyeztetés (csonkamenet/kiállítás), CRITICAL=azonnali életveszély (VÉSZLEÁLLÁS). "
                "Kötelező rádiós minták (hangnem/referencia): "
                "Kisebb hiba: \"Központ: vettem, nem prioritás. Ha a fék és a kormányzás rendben van, folytassa a járatot a végállomásig, ott jelezze.\" "
                "Csonkamenet: \"Központ: a késés nem hozható be. A(z) [megálló] megállóig közlekedik, ott utasleszállítás után forduljon vissza.\" "
                "Biztonsági megállás: \"Központ: azonnal álljon meg biztonságos helyen, áramtalanítson, és szállítsa le az utasokat!\" "
                "Természetes, nyelvtanilag helyes magyar közlekedési szaknyelvet használj. "
                "Soha ne találj ki értelmetlen összetett szavakat és ne írj CSUPA NAGYBETŰS zagyvaságot. "
                "A directive_title normál mondatkezdő/nagybetűs megfogalmazás legyen: 2-5 szavas, konkrét intézkedés az adott hibára/helyzetre (ne sablon, ne másolt példacím). "
                "SI mértékegységben gondolkodj (m, m/s, s, °C). A bemeneti sebesség km/h-ban is érkezhet, pontosan értelmezd. "
                "KIZÁRÓLAG érvényes JSON-t adj vissza. Nincs markdown, nincs extra szöveg."
            )

        schema = (
            " JSON schema (all keys required): {"
            "\"status_tag\": string (one of FOLYTATJA|RÖVIDÍTÉS|KIÁLLÁS|VÉSZLEÁLLÁS or another clear short Hungarian ops tag),"
            "\"severity\": string (one of LOW|MEDIUM|HIGH|CRITICAL),"
            "\"directive_title\": string (2-5 szavas, konkrét intézkedés az adott helyzetre/hibára; ne használj példaszöveget, ne másolj sablont),"
            "\"cancels_route\": boolean,"
            "\"target_stop\": string|null,"
            "\"require_user_stop_choice\": boolean,"
            "\"action_button_label\": string (short dynamic button label matching the order),"
            "\"requires_follow_up\": boolean,"
            "\"follow_up_hint\": string|null,"
            "\"dispatch_message\": string (realistic Hungarian BKK/Volán TETRA/control radio order from Központ)"
            "}"
        )

        autonomy = (
            " TACTICAL AUTONOMY RULES (assess safety & operability proportionally, no overreaction, no recklessness): "
            "1) MINOR / NON-BLOCKING DEFECTS (single door-leaf glitch, passenger display/IBIS fault, minor rattle, non-critical sensor/acronym warning): "
            "   autonomously order ISOLATION/BYPASS and CONTINUE SERVICE (FOLYTATJA, cancels_route: false, severity: LOW/MEDIUM), "
            "   or continue to terminus for end-of-shift inspection. Do NOT cancel a route for trivial issues. "
            "2) OPERATIONAL DEGRADATION / SEVERE DELAY: weigh delay_sec against remaining_runtime_sec "
            "   (scheduled_runtime_sec - elapsed_runtime_sec) and tour_completion_pct: "
            "   - If >= 85% complete AND safe, PREFER finishing route and cutting layover time instead of absurd late short-turn. "
            "   - If early/mid-route with large delay that would destroy the return departure, autonomously order SMART SHORT-TURN "
            "     (RÖVIDÍTÉS, cancels_route: true, severity: HIGH) and PICK THE BEST SPECIFIC STOP FROM next_stops as target_stop. "
            "   - Only set require_user_stop_choice: true when next_stops is empty/unusable. "
            "3) ESCALATING / CRITICAL DANGER (fire, smoke, brake/steering loss, major collision, fuel/air leak, door unsafe to move): "
            "   autonomously order IMMEDIATE SAFETY STOP & EVACUATION (VÉSZLEÁLLÁS, cancels_route: true, severity: CRITICAL). "
            "4) GARAGE PULL-OUT (unrepairable non-emergency breakdown, A/C failure in extreme heat with distressed passengers, unsafe vehicle): "
            "   order KIÁLLÁS (cancels_route: true, severity: HIGH). "
            "5) DRIVER HISTORY: if driver history shows recurring speeding/harsh braking/self-inflicted delays, be sharper and more skeptical in your order. "
            "6) SEVERITY MAPPING: LOW = informational/note; MEDIUM = operational degradation (check needed); "
            "   HIGH = serious fault/endangerment (short-turn/pull-out); CRITICAL = immediate life threat (emergency stop). "
            "7) FOLLOW-UP: set requires_follow_up=true only when a physical check/bypass action is needed at next stop/depot "
            "(e.g. door isolation verification, brake test, electronics reset). Set follow_up_hint to a short specific instruction. "
            "8) Write dispatch_message in terse realistic Hungarian radio style (önözés, operational)."
        )

        if mode == "delay":
            return base + (
                " Task: autonomous delay decision (50%+ schedule delay trigger). "
                "LAYOVER CONTEXT: The payload includes 'layover_sec' (configured turnaround/layover time at terminus, default 600s) "
                "and 'net_return_delay_sec' (delay_sec - layover_sec). "
                "If net_return_delay_sec <= 0, the inbound delay is fully absorbed by layover and outbound departure is NOT at risk. "
                "If net_return_delay_sec > 0, the outbound departure WILL be delayed by that amount. "
                "Use this to distinguish 'late inbound but covered by layover' vs 'outbound departure broken'. "
                "Only recommend short-turn/cancel when net_return_delay_sec > 0 AND unrecoverable. "
            ) + schema + autonomy
        if mode == "incident":
            return base + (
                " Task: autonomous incident/breakdown triage and directive. Use ONLY the newly submitted incident object, current telemetry, and numeric trip metrics in the payload; ignore any assumption about previous incidents. "
                "CONDITIONS CONTEXT: The payload includes 'conditions' with 'is_night', 'is_freezing', and 'tags' (e.g., ['night', 'freezing']). "
                "Consider weather/visibility in triage: freezing conditions affect braking distance, night reduces visibility. "
                "Adjust severity and directive accordingly (e.g., brake failure in freezing = higher severity). "
            ) + schema + autonomy
        # grading
        if lang == "en":
            return base + (
                " Task: grade the driver's run/shift and update the driver file. "
                "Evaluate: early departures (delay_sec < early_threshold_sec only), hard braking, hard acceleration, jerk/passenger comfort (comfort_score 0-100, standing_comfort_penalties), "
                "speeding (only when speed limit known: max_overspeed_kmh, overspeed_duration_sec, speeding_count), "
                "high-speed cornering (high lateral G), AI dispatch compliance, delay causes (TRAFFIC vs SLOW_DRIVING), and incidents. "
                "CRITICAL: NEVER measure, mention, or penalize stop dwell time / time spent stopped at stops, because the driver intentionally holds at stops to burn early time. "
                "CONDITIONS CONTEXT: The payload includes 'conditions' with 'is_night', 'is_freezing', and 'tags' (e.g., ['night', 'freezing']). "
                "When is_freezing is true, braking thresholds are relaxed (winter conditions) - do NOT penalize careful winter braking as harshly as dry daytime braking. "
                "When is_night is true, consider reduced visibility. "
                "Be strict and escalate if recurring issues appear in driver history. "
                "Return JSON with keys: score (0-100 int), rating (string), summary (string), critique (array of strings), action_items (array of strings), "
                "recurring_issues (array of strings), strengths (array of strings), compliance_notes (array of strings), driver_file_note (string)."
            )
        return base + (
            " Feladat: értékeld a sofőr menetét/műszakját és frissítsd a sofőr aktát. "
            "Értékeld: korai indulás (CSAK ha delay_sec < early_threshold_sec), erős fékezés, erős gyorsítás, rántás/utaskényelem (comfort_score 0-100, standing_comfort_penalties), "
            "gyorshajtás (csak ha ismert a sebességhatár: max_overspeed_kmh, overspeed_duration_sec, speeding_count), "
            "nagy sebességű kanyarodás (magas oldalg-erő), AI utasítások betartása, késés okai (FORGALOM vs LASSÚ HALADÁS), incidensek. "
            "KRITIKUS: SOHA ne mérd, ne említsd és ne büntesd a megállóhelyi állásidőt / megállóban töltött időt, mert a sofőr szándékosan kivárja a korai időt. "
            "FELTÉTELEK KONTEXTSZTUSZ: A payload tartalmazza a 'conditions' objektumot 'is_night', 'is_freezing', 'tags' mezőkkel (pl. ['night', 'freezing']). "
            "Ha is_freezing igaz, a fékezési küszöbök lazulak (téli viszonyok) - NE büntesd a körültekintő téli fékezést olyan erősen, mint száraz nappali fékezést. "
            "Ha is_night igaz, vegye figyelembe a csökkent láthatóságot. "
            "Légy szigorú, és súlyosbítsd a megállapítást, ha a hiba visszatérő a sofőr előéletében. "
            "Adj vissza JSON-t ezekkel a kulcsokkal: score (0-100 int), rating (string), summary (string), critique (string tömb), action_items (string tömb), "
            "recurring_issues (string tömb), strengths (string tömb), compliance_notes (string tömb), driver_file_note (string)."
        )

    def _user_prompt(self, mode: str, payload: Dict[str, Any]) -> str:
        return json.dumps({"mode": mode, "language": self._lang, "units": "SI_preferred", "data": payload}, ensure_ascii=False, indent=2)

    async def _call(self, mode: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        started = time.time()
        debug: Dict[str, Any] = {
            "ts": started,
            "mode": mode,
            "request": None,
            "response_raw_text": None,
            "response_cleaned_text": None,
            "response_json": None,
            "parsed": None,
            "error": None,
            "duration_ms": None,
            "used_fallback": False,
        }

        api_key = str(self.config.get("nvidia_api_key", "") or "")
        if not _is_key_configured(api_key):
            debug["error"] = "missing_api_key"
            debug["duration_ms"] = int((time.time() - started) * 1000)
            self._last_debug = debug
            raise RuntimeError("missing_api_key")

        base_url = str(self.config.get("nvidia_base_url", "https://integrate.api.nvidia.com/v1")).rstrip("/")
        url = f"{base_url}/chat/completions"
        body: Dict[str, Any] = {
            "model": self.config.get("nvidia_model", "moonshotai/kimi-k2.5"),
            "stream": False,
            "messages": [
                {"role": "system", "content": self._system_prompt(mode)},
                {"role": "user", "content": self._user_prompt(mode, payload)},
            ],
            "max_tokens": 2048,
            "temperature": 0.35,
        }
        reasoning = str(self.config.get("reasoning_effort", "") or "").strip()
        if reasoning:
            body["reasoning_effort"] = reasoning
        else:
            # NIM thinking templates (e.g. nemotron-3-nano) can consume tokens in hidden reasoning
            # and return empty content unless thinking is disabled. Keep responses fast/JSON-only.
            body["max_tokens"] = 1024
            body["chat_template_kwargs"] = {"enable_thinking": False}

        headers = {
            "Authorization": f"Bearer {_mask_debug_key(api_key)}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        debug["request"] = {"url": url, "headers": headers, "body": body}

        try:
            # Increase timeout for slow API responses (especially grading with large prompts)
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, headers={
                    "Authorization": f"Bearer {api_key}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                }, json=body)
                resp.raise_for_status()
                data = resp.json()
            debug["response_json"] = data

            choices = data.get("choices") or []
            if not choices:
                raise ValueError("no_choices")
            message = choices[0].get("message") or {}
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
                            logger.debug(f'_call: skipping non-text content part type={part.get("type")}')
                    elif isinstance(part, str):
                        parts.append(part)
                    else:
                        logger.debug(f'_call: skipping unknown content part type={type(part).__name__}')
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
                    raw_for_parse = reasoning_content

            if not raw_for_parse.strip():
                raise ValueError("invalid_content")
            debug["response_raw_text"] = content
            if raw_for_parse is not content:
                debug["response_reasoning_content_raw"] = raw_for_parse[:20000]
            cleaned = _strip_think_and_fences(raw_for_parse)
            debug["response_cleaned_text"] = cleaned
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                raise ValueError("json_not_object")
            debug["parsed"] = parsed
            debug["duration_ms"] = int((time.time() - started) * 1000)
            self._last_debug = debug
            return parsed
        except Exception as e:
            debug["error"] = _format_ai_error(e)
            debug["duration_ms"] = int((time.time() - started) * 1000)
            self._last_debug = debug
            raise

    def _finalize_debug(self, mode: str, payload: Dict[str, Any], final_result: Dict[str, Any], fallback_reason: str = "") -> None:
        dbg = getattr(self, "_last_debug", None) or {
            "ts": time.time(), "mode": mode, "request": None, "response_raw_text": None,
            "response_cleaned_text": None, "response_json": None, "parsed": None,
            "error": fallback_reason or None, "duration_ms": None,
        }
        dbg["mode"] = mode
        dbg["input_payload"] = payload
        dbg["final_result"] = final_result
        dbg["fallback_used"] = bool(final_result.get("fallback_used"))
        dbg["fallback_reason"] = fallback_reason or final_result.get("fallback_reason")
        for k in ("response_raw_text", "response_cleaned_text"):
            v = dbg.get(k)
            if isinstance(v, str) and len(v) > 20000:
                dbg[k] = v[:20000] + "\n...[truncated]"
        self._record_debug(dbg)

    def _normalize_ops_result(self, result: Dict[str, Any], *, mode: str) -> Dict[str, Any]:
        next_stops = _normalize_next_stops((result.get("_context_next_stops") or []))
        # Required keys for ops responses: missing/empty => fallback (handled by caller).
        raw_status = result.get("status_tag")
        raw_severity = result.get("severity")
        raw_title = result.get("directive_title")
        raw_message = result.get("dispatch_message")
        status_tag_text = _as_text(raw_status, 40)
        severity_text = _as_text(raw_severity, 20)
        directive_title = _as_text(raw_title, 80)
        dispatch_message = _as_text(raw_message, 1000)
        # Log silent coercions for debugging
        if raw_status is not None and status_tag_text != str(raw_status):
            logger.debug(f"normalize_ops_result: status_tag coerced from {raw_status!r} to {status_tag_text!r}")
        if raw_severity is not None and severity_text != str(raw_severity):
            logger.debug(f"normalize_ops_result: severity coerced from {raw_severity!r} to {severity_text!r}")
        if raw_title is not None and directive_title != str(raw_title):
            logger.debug(f"normalize_ops_result: directive_title coerced from {raw_title!r} to {directive_title!r}")
        if raw_message is not None and dispatch_message != str(raw_message):
            logger.debug(f"normalize_ops_result: dispatch_message coerced from {raw_message!r} to {dispatch_message!r}")
        if not status_tag_text or not directive_title or not dispatch_message:
            missing = []
            if not status_tag_text:
                missing.append("status_tag")
            if not directive_title:
                missing.append("directive_title")
            if not dispatch_message:
                missing.append("dispatch_message")
            raise ValueError("missing_required_keys:" + ",".join(missing))

        status_tag = _normalize_status_tag(status_tag_text, "FOLYTATJA")
        severity = _normalize_severity(severity_text, "LOW")
        cancels_route_raw = result.get("cancels_route")
        cancels_route = _as_bool(cancels_route_raw, False)
        if cancels_route_raw is not None and cancels_route != bool(cancels_route_raw):
            logger.debug(f"normalize_ops_result: cancels_route coerced from {cancels_route_raw!r} to {cancels_route!r}")
        target_stop = result.get("target_stop")
        if isinstance(target_stop, str):
            target_stop = target_stop.strip() or None
        else:
            if target_stop is not None:
                logger.debug(f"normalize_ops_result: target_stop coerced from {target_stop!r} (type: {type(target_stop).__name__}) to None")
            target_stop = None
        require_user_stop_choice_raw = result.get("require_user_stop_choice")
        require_user_stop_choice = _as_bool(require_user_stop_choice_raw, False)
        if require_user_stop_choice_raw is not None and require_user_stop_choice != bool(require_user_stop_choice_raw):
            logger.debug(f"normalize_ops_result: require_user_stop_choice coerced from {require_user_stop_choice_raw!r} to {require_user_stop_choice!r}")
        requires_follow_up_raw = result.get("requires_follow_up")
        requires_follow_up = _as_bool(requires_follow_up_raw, False)
        if requires_follow_up_raw is not None and requires_follow_up != bool(requires_follow_up_raw):
            logger.debug(f"normalize_ops_result: requires_follow_up coerced from {requires_follow_up_raw!r} to {requires_follow_up!r}")
        follow_up_hint = result.get("follow_up_hint")
        if isinstance(follow_up_hint, str):
            follow_up_hint = follow_up_hint.strip() or None
        else:
            if follow_up_hint is not None:
                logger.debug(f"normalize_ops_result: follow_up_hint coerced from {follow_up_hint!r} (type: {type(follow_up_hint).__name__}) to None")
            follow_up_hint = None

        # If AI picked a stop not in provided list, force local choice (no guessing).
        if target_stop and next_stops and target_stop not in next_stops:
            require_user_stop_choice = True
            target_stop = None
        # If model asks for short-turn/cancel-like action but no valid stop, require local choice.
        if cancels_route and not target_stop and status_tag in {"RÖVIDÍTÉS", "KIÁLLÁS"} and not require_user_stop_choice:
            # Only force when we truly have no target; caller/UI can still resolve.
            require_user_stop_choice = len(next_stops) == 0
        if require_user_stop_choice:
            target_stop = None

        # Consistency enforcement (post-parse): status_tag <-> cancels_route <-> target/choice
        if (not cancels_route) and status_tag in {"RÖVIDÍTÉS", "KIÁLLÁS", "VÉSZLEÁLLÁS"}:
            # RÖVIDÍTÉS with explicit short-turn target/choice implies cancellation; otherwise normalize to continue.
            if status_tag == "RÖVIDÍTÉS" and (target_stop or require_user_stop_choice):
                cancels_route = True
            else:
                status_tag = "FOLYTATJA"
        if status_tag in {"VÉSZLEÁLLÁS", "KIÁLLÁS"}:
            cancels_route = True
        if status_tag == "RÖVIDÍTÉS" and (target_stop or require_user_stop_choice):
            cancels_route = True

        action_button_label = _as_text(result.get("action_button_label"), 48)
        if not action_button_label:
            action_button_label = "Végrehajtva" if not cancels_route else "Új járat"
        dispatch_message = _sanitize_dispatch_message_hu(dispatch_message)

        # Back-compat fields for existing frontend/engine paths
        decision = "CONTINUE"
        if status_tag == "RÖVIDÍTÉS":
            decision = "SHORT_TURN"
        elif status_tag in {"KIÁLLÁS", "VÉSZLEÁLLÁS"} and cancels_route:
            decision = "CANCEL_AND_WAIT" if require_user_stop_choice or not target_stop else "SHORT_TURN"
        directive = "CONTINUE_SERVICE"
        if cancels_route:
            if status_tag == "VÉSZLEÁLLÁS":
                directive = "STOP_NOW"
            elif status_tag == "RÖVIDÍTÉS":
                directive = "NEXT_STOP"
            elif status_tag == "KIÁLLÁS":
                directive = "END_OF_ROUTE"
            else:
                directive = "CUSTOM"
        if not cancels_route:
            directive = "CONTINUE_SERVICE"

        return {
            "status_tag": status_tag,
            "severity": severity,
            "directive_title": directive_title,
            "cancels_route": cancels_route,
            "target_stop": target_stop,
            "require_user_stop_choice": require_user_stop_choice,
            "action_button_label": action_button_label,
            "requires_follow_up": requires_follow_up,
            "follow_up_hint": follow_up_hint,
            "dispatch_message": dispatch_message,
            # compatibility
            "decision": decision,
            "directive": directive,
            "directive_text": directive_title,
            "saveable": (not cancels_route),
            "fallback_used": False,
        }

    # -------------------- Delay decision --------------------
    def _fallback_delay(self, payload: Dict[str, Any], reason: str = "fallback") -> Dict[str, Any]:
        lang = self._lang
        next_stops = _normalize_next_stops(payload.get("next_stops"))
        delay_sec = float(payload.get("delay_sec") or 0)
        layover_sec = float(payload.get("layover_sec") or 600)
        net_return_delay_sec = float(payload.get("net_return_delay_sec") or max(0, delay_sec - layover_sec))
        scheduled = float(payload.get("scheduled_runtime_sec") or 0)
        completion = float(payload.get("tour_completion_pct") or 0)
        remaining_ratio = max(0.0, 1.0 - (completion / 100.0))
        remaining_sec = scheduled * remaining_ratio
        ratio = (delay_sec / scheduled) if scheduled > 0 else 0
        # Conservative fallback: only short-turn/cancel when net return delay is clearly unrecoverable and early enough.
        # Use net_return_delay_sec for decision - if <= 0, delay is covered by layover.
        severe = net_return_delay_sec > 0 and (ratio >= 0.8 or (remaining_sec > 0 and net_return_delay_sec > remaining_sec * 0.8 and completion < 85))
        target = next_stops[0] if next_stops else None

        if severe and target:
            status_tag = "RÖVIDÍTÉS"
            severity = "HIGH"
            directive_title = "Csonkamenet fordulóig"
            cancels_route = True
            require_choice = False
            action = "Új járat" if lang == "hu" else "New trip"
            if lang == "hu":
                msg = (f"Központ: {int(delay_sec)} s késés (tartózkodás {int(layover_sec)} s után {int(net_return_delay_sec)} s visszaindulási késés), "
                       f"a hátralévő menetidővel nem hozható be. {target} megállóig közlekedjen, ott utascsere, forduljon vissza.")
            else:
                msg = (f"Control: {int(delay_sec)} s delay (layover {int(layover_sec)} s, net return delay {int(net_return_delay_sec)} s) "
                       f"unrecoverable with remaining runtime. Run to {target}, disembark, short-turn.")
            requires_follow_up = False
            follow_up_hint = None
        elif severe and not target:
            status_tag = "KIÁLLÁS"
            severity = "HIGH"
            directive_title = "Megálló választása szükséges"
            cancels_route = True
            require_choice = True
            target = None
            action = "Megálló mentése" if lang == "hu" else "Save stop"
            if lang == "hu":
                msg = (f"Központ: {int(delay_sec)} s késés (tartózkodás {int(layover_sec)} s után {int(net_return_delay_sec)} s visszaindulási késés), "
                       f"érvényes fordulómegálló nem érhető el. Válasszon megállót a helyi listából, ott utascsere és fordulás.")
            else:
                msg = (f"Control: {int(delay_sec)} s delay (layover {int(layover_sec)} s, net return delay {int(net_return_delay_sec)} s) "
                       f"unrecoverable and no valid short-turn stop available. Select a stop locally, then short-turn.")
            requires_follow_up = False
            follow_up_hint = None
        else:
            status_tag = "FOLYTATJA"
            severity = "LOW"
            if net_return_delay_sec <= 0:
                directive_title = "Menet folytatása (késés befér a tartózkodásba)"
                if lang == "hu":
                    msg = (f"Központ: vettem. {int(delay_sec)} s késés, de tartózkodás {int(layover_sec)} s miatt "
                           f"visszaindulás nem késik ({int(net_return_delay_sec)} s). Folytassa az útvonalon, biztonságosan tartsa a menetrendet.")
                else:
                    msg = (f"Control: received. {int(delay_sec)} s delay absorbed by {int(layover_sec)} s layover, "
                           f"net return delay {int(net_return_delay_sec)} s. Continue service, keep timetable safely.")
            else:
                directive_title = "Menet folytatása"
                if lang == "hu":
                    msg = (f"Központ: vettem. {int(delay_sec)} s késés, nettó visszaindulási késés {int(net_return_delay_sec)} s. "
                           f"Folytassa az útvonalon, a késést ne növelje, biztonságosan tartsa a menetrendet.")
                else:
                    msg = (f"Control: received. {int(delay_sec)} s delay, net return delay {int(net_return_delay_sec)} s. "
                           f"Continue service. Do not increase delay; keep timetable safely.")
            cancels_route = False
            require_choice = False
            target = None
            action = "Vettem" if lang == "hu" else "Acknowledged"
            requires_follow_up = False
            follow_up_hint = None

        return {
            "status_tag": f"OFFLINE {status_tag}",
            "severity": severity,
            "directive_title": directive_title,
            "cancels_route": cancels_route,
            "target_stop": target,
            "require_user_stop_choice": require_choice,
            "action_button_label": action,
            "requires_follow_up": requires_follow_up,
            "follow_up_hint": follow_up_hint,
            "dispatch_message": msg,
            "decision": "SHORT_TURN" if (cancels_route and target) else ("CANCEL_AND_WAIT" if (cancels_route and not target) else "CONTINUE"),
            "directive": "NEXT_STOP" if (cancels_route and target) else ("CUSTOM" if cancels_route else "CONTINUE_SERVICE"),
            "directive_text": directive_title,
            "saveable": not cancels_route,
            "fallback_used": True,
            "fallback_reason": reason,
        }

    def _validate_delay(self, result: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        result = dict(result)
        result["_context_next_stops"] = payload.get("next_stops") or []
        return self._normalize_ops_result(result, mode="delay")

    async def decide_delay(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            raw = await self._call("delay", payload)
            result = self._validate_delay(raw, payload)
            self._finalize_debug("delay", payload, result)
            return result
        except Exception as e:
            reason = _format_ai_error(e)
            result = self._fallback_delay(payload, reason=reason)
            self._finalize_debug("delay", payload, result, fallback_reason=reason)
            return result

    # -------------------- Incident decision --------------------
    def _fallback_incident(self, payload: Dict[str, Any], reason: str = "fallback") -> Dict[str, Any]:
        lang = self._lang
        incident = (payload.get("incident") or {}) if isinstance(payload.get("incident"), dict) else {}
        incident_type = str(incident.get("incident_type") or "CUSTOM").upper()
        custom = str(incident.get("custom_incident") or "").strip()
        note = str(incident.get("note") or "").strip()
        text_blob = f"{incident_type} {custom} {note}".lower()

        severe_keywords = ["robban", "explod", "tűz", "tuz", "fire", "füst", "fust", "smoke", "fék", "fek", "brake", "kormány", "kormany", "steering", "olaj", "szivárg", "szivarg", "leak", "gáz", "gaz"]
        has_severe_keyword = any(k in text_blob for k in severe_keywords)
        if incident_type == "CRASH" or has_severe_keyword:
            return {
                "status_tag": "OFFLINE VÉSZLEÁLLÁS",
                "severity": "CRITICAL",
                "directive_title": "Azonnali biztonsági megállás",
                "cancels_route": True,
                "target_stop": None,
                "require_user_stop_choice": False,
                "action_button_label": "Megálltam",
                "requires_follow_up": False,
                "follow_up_hint": None,
                "dispatch_message": "Központ: azonnal álljon meg biztonságos helyen, veszély esetén áramtalanítson, utasokat biztonságba. További intézkedésig ne induljon." if lang == "hu" else "Control: stop immediately in a safe place, secure vehicle/passengers. Do not proceed until further instructions.",
                "decision": "CANCEL_AND_WAIT",
                "directive": "STOP_NOW",
                "directive_text": "Azonnali biztonsági megállás",
                "saveable": False,
                "fallback_used": True,
                "fallback_reason": reason,
            }

        # Minor/non-critical fallback default: continue service, inspect later.
        return {
            "status_tag": "OFFLINE FOLYTATJA",
            "severity": "LOW",
            "directive_title": "Menet folytatása, ellenőrzés később",
            "cancels_route": False,
            "target_stop": None,
            "require_user_stop_choice": False,
            "action_button_label": "Rendben",
            "requires_follow_up": False,
            "follow_up_hint": None,
            "dispatch_message": "Központ: vettem, nem prioritás. Ha a jármű biztonságosan üzemel, folytassa a járatot. Nap végén a telephelyen vizsgálják meg." if lang == "hu" else "Control: received, not priority. If vehicle is safe to operate, continue service. Inspect at depot end of shift.",
            "decision": "CONTINUE",
            "directive": "CONTINUE_SERVICE",
            "directive_text": "Menet folytatása, ellenőrzés később",
            "saveable": True,
            "fallback_used": True,
            "fallback_reason": reason,
        }

    def _validate_incident(self, result: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        result = dict(result)
        result["_context_next_stops"] = (payload.get("telemetry") or {}).get("next_stops") if isinstance(payload.get("telemetry"), dict) else []
        return self._normalize_ops_result(result, mode="incident")

    def _sanitize_incident_payload(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Build a clean incident-only prompt payload.

        Pass ONLY the newly submitted incident object, current telemetry, and numeric trip metrics.
        Exclude active_warning, last_dispatch, events, and any previous incident fields/text.
        """
        incident = payload.get("incident") if isinstance(payload.get("incident"), dict) else {}

        # Accept telemetry from either key; keep it as live snapshot only.
        telemetry_raw = payload.get("telemetry") if isinstance(payload.get("telemetry"), dict) else {}
        telemetry: Dict[str, Any] = {}
        for k in (
            "route", "bus_type", "speed_kmh", "speed_limit_kmh", "delay_sec",
            "scheduled_runtime_sec", "tour_completion_pct", "current_stop", "next_stops",
            "doors_open", "electrics_ok", "collision", "in_game_time", "in_game_hour", "ambient_temp_c",
        ):
            if k in telemetry_raw:
                telemetry[k] = telemetry_raw.get(k)

        # Numeric trip metrics only (no warnings/dispatch/events/incident history).
        metrics_src: Dict[str, Any] = {}
        if isinstance(payload.get("trip_metrics"), dict):
            metrics_src = payload.get("trip_metrics") or {}
        elif isinstance(payload.get("metrics"), dict):
            metrics_src = payload.get("metrics") or {}
        elif isinstance(payload.get("trip"), dict) and isinstance((payload.get("trip") or {}).get("metrics"), dict):
            metrics_src = ((payload.get("trip") or {}).get("metrics") or {})

        numeric_metric_keys = (
            "samples", "hard_brake_count", "hard_accel_count", "high_lateral_g_count",
            "speeding_count", "early_departure_count", "max_speed_kmh", "max_delay_sec",
            "min_delay_sec", "dispatch_compliance_miss_count", "incident_count",
        )
        trip_metrics: Dict[str, Any] = {}
        for k in numeric_metric_keys:
            v = metrics_src.get(k)
            if isinstance(v, bool):
                trip_metrics[k] = int(v)
            elif isinstance(v, (int, float)):
                trip_metrics[k] = v

        clean_incident = {
            "incident_type": incident.get("incident_type"),
            "custom_incident": incident.get("custom_incident", ""),
            "note": incident.get("note", ""),
        }

        # ONLY these fields (plus harmless units marker is omitted to follow instruction strictly).
        return {
            "incident": clean_incident,
            "telemetry": telemetry,
            "trip_metrics": trip_metrics,
        }

    async def decide_incident(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        clean_payload = self._sanitize_incident_payload(payload)
        try:
            raw = await self._call("incident", clean_payload)
            result = self._validate_incident(raw, clean_payload)
            self._finalize_debug("incident", clean_payload, result)
            return result
        except Exception as e:
            reason = _format_ai_error(e)
            result = self._fallback_incident(clean_payload, reason=reason)
            self._finalize_debug("incident", clean_payload, result, fallback_reason=reason)
            return result

    # -------------------- Grading (kept strict) --------------------
    def _fallback_grade(self, payload: Dict[str, Any], reason: str = "fallback") -> Dict[str, Any]:
        lang = self._lang
        m = payload.get("metrics") or {}
        hist = payload.get("driver_profile") or {}
        prev_issues = [str(x).lower() for x in (hist.get("recurring_issues") or [])]

        score = 100
        critique: List[str] = []
        actions: List[str] = []
        recurring: List[str] = []
        strengths: List[str] = []
        compliance: List[str] = []

        early = int(m.get("early_departure_count") or 0)
        hard_brakes = int(m.get("hard_brake_count") or 0)
        hard_accels = int(m.get("hard_accel_count") or 0)
        speeding = int(m.get("speeding_count") or 0)
        high_g = int(m.get("high_lateral_g_count") or 0)
        compliance_misses = int(m.get("dispatch_compliance_miss_count") or 0)
        incidents_count = int(m.get("incident_count") or 0)
        max_delay = float(m.get("max_delay_sec") or 0)
        delay_reason = str(payload.get("trip", {}).get("delay_reason") or "")

        # NEW: Passenger Comfort / G-Force Envelope
        comfort_score = float(m.get("comfort_score") or 100.0)
        standing_comfort_penalties = int(m.get("standing_comfort_penalties") or 0)

        # NEW: Speed-Limit Delta & Zone Awareness
        max_overspeed_kmh = float(m.get("max_overspeed_kmh") or 0.0)
        overspeed_duration_sec = float(m.get("overspeed_duration_sec") or 0.0)

        def penalize(points: int, msg_hu: str, msg_en: str, issue_key: str = "", action_hu: str = "", action_en: str = ""):
            nonlocal score
            score -= points
            critique.append(msg_hu if lang == "hu" else msg_en)
            if issue_key:
                recurring.append(issue_key)
            if action_hu or action_en:
                actions.append(action_hu if lang == "hu" else action_en)

        if early > 0:
            penalize(12 + min(10, early * 2), f"Korai indulás észlelve ({early} eset).", f"Early departures detected ({early}).", "Korai indulás / Early departures", "Tartsa a menetrendet; korán ne induljon.", "Keep timetable; do not depart early.")
        if hard_brakes > 0:
            penalize(8 + min(12, hard_brakes * 2), f"Erős fékezések: {hard_brakes}.", f"Hard braking events: {hard_brakes}.", "Erős fékezés / Hard braking", "Nagyobb követési távolság, előrelátó fékezés.", "Increase following distance and brake earlier.")
        if hard_accels > 0:
            penalize(5 + min(8, hard_accels), f"Durva gyorsítások: {hard_accels}.", f"Harsh accelerations: {hard_accels}.", "Durva gyorsítás / Harsh acceleration", "Simább gázadás.", "Accelerate smoothly.")
        if speeding > 0:
            penalize(10 + min(15, speeding * 2), f"Sebességtúllépés: {speeding} eset.", f"Speeding events: {speeding}.", "Sebességtúllépés / Speeding", "Tartsa a sebességhatárt.", "Respect speed limits.")
        if high_g > 0:
            penalize(8 + min(10, high_g * 2), f"Nagy oldalg-erő kanyarban: {high_g} eset.", f"High lateral G in corners: {high_g}.", "Veszélyes kanyarodás / Unsafe cornering", "Kanyar előtt lassítson.", "Slow before corners.")
        if compliance_misses > 0:
            penalize(15 + min(15, compliance_misses * 5), f"Diszpécseri utasítás figyelmen kívül hagyása: {compliance_misses}.", f"Dispatcher instruction non-compliance: {compliance_misses}.", "Utasítás-megtagadás / Dispatch non-compliance", "A diszpécseri utasítás végrehajtandó.", "Dispatcher instructions are mandatory.")
        if incidents_count > 0:
            penalize(min(10, incidents_count * 3), f"Jelentett incidensek száma: {incidents_count}.", f"Reported incidents: {incidents_count}.", "Incidens / Incident", "Incidensnél szabályos jelentés és biztonságos kezelés.", "Handle incidents safely and by procedure.")
        if delay_reason == "SLOW_DRIVING" and max_delay >= float(payload.get("trip", {}).get("scheduled_runtime_sec") or 0) * 0.5:
            penalize(10, "A késés oka lassú haladás. Ez üzemviteli hiba.", "Delay cause was slow driving. Operational failure.", "Lassú haladás miatti késés / Delay from slow driving", "Tartsa a forgalom ritmusát szabályosan.", "Keep lawful traffic pace.")

        # NEW: Passenger comfort penalty based on comfort_score
        if comfort_score < 100.0:
            # Penalize based on how much comfort score was lost (0-100 scale)
            comfort_loss = 100.0 - comfort_score
            if comfort_loss > 0:
                # Scale: up to 15 points for comfort issues
                penalty_points = min(15, int(comfort_loss * 0.3))
                if penalty_points > 0:
                    penalize(penalty_points, f"Utaskényelem csökkenése (comfort_score: {comfort_score:.1f}).", f"Passenger comfort reduced (comfort_score: {comfort_score:.1f}).", "Utaskényelem / Passenger comfort", "Kerülje a hirtelen fékezéseket és gyorsításokat.", "Avoid harsh braking and acceleration.")

        # NEW: Speed-limit delta penalties
        if max_overspeed_kmh > 0:
            # Penalize based on max overspeed
            if max_overspeed_kmh > 10.0:
                penalize(12, f"Maximális túllépés: {max_overspeed_kmh:.1f} km/h.", f"Max overspeed: {max_overspeed_kmh:.1f} km/h.", "Túllépés / Overspeed", "Tartsa a sebességhatárt szigorúan.", "Strictly observe speed limits.")
            elif max_overspeed_kmh > 5.0:
                penalize(8, f"Túllépés: {max_overspeed_kmh:.1f} km/h.", f"Overspeed: {max_overspeed_kmh:.1f} km/h.", "Túllépés / Overspeed", "Tartsa a sebességhatárt.", "Observe speed limits.")
        if overspeed_duration_sec > 30.0:
            # Penalize sustained overspeed
            penalty_points = min(10, int(overspeed_duration_sec / 30))
            if penalty_points > 0:
                penalize(penalty_points, f"Hosszú ideig tartó túllépés ({overspeed_duration_sec:.0f} mp).", f"Sustained overspeed ({overspeed_duration_sec:.0f} s).", "Tartós túllépés / Sustained overspeed", "Kerülje a tartós gyorshajtást.", "Avoid sustained speeding.")

        repeated = [r for r in recurring if r.lower() in prev_issues]
        if repeated:
            score -= min(10, 3 * len(repeated))
            critique.append(f"Visszatérő hiba: {', '.join(repeated)}." if lang == "hu" else f"Recurring issues: {', '.join(repeated)}.")
            actions.append("Azonnali korrekció szükséges a visszatérő hibáknál." if lang == "hu" else "Immediate correction required for recurring issues.")

        if early == 0:
            strengths.append("Nem volt korai indulás." if lang == "hu" else "No early departures.")
        if speeding == 0 and high_g == 0 and max_overspeed_kmh == 0:
            strengths.append("Sebesség/kanyarodás terén nem volt kritikus hiba." if lang == "hu" else "No critical speeding/cornering issue.")
        if hard_brakes == 0 and hard_accels == 0 and comfort_score >= 95.0:
            strengths.append("Sima járművezetés, kiváló utaskényelem." if lang == "hu" else "Smooth driving, excellent passenger comfort.")
        elif hard_brakes == 0 and hard_accels == 0:
            strengths.append("Sima járművezetés." if lang == "hu" else "Smooth driving.")

        score = max(0, min(100, int(round(score))))
        if score >= 90:
            rating = "Megfelelő (szoros felügyelettel)" if lang == "hu" else "Acceptable (under watch)"
        elif score >= 75:
            rating = "Gyenge / javítandó" if lang == "hu" else "Weak / needs improvement"
        elif score >= 55:
            rating = "Nem megfelelő" if lang == "hu" else "Unsatisfactory"
        else:
            rating = "Kritikus / alkalmatlan jelölt" if lang == "hu" else "Critical / unfit"

        if not critique:
            critique.append("Nincs értékelhető hiba a rendelkezésre álló adatok alapján." if lang == "hu" else "No evaluable faults in available data.")
        if not actions:
            actions.append("Tartsa a fegyelmet és a biztonságos vezetést." if lang == "hu" else "Maintain discipline and safe driving.")

        summary = (f"Pontszám: {score}/100. {rating}. A megállóhelyi állásidő nem került értékelésre." if lang == "hu" else f"Score: {score}/100. {rating}. Stop dwell time was not evaluated.")
        driver_note = (f"Utolsó értékelés: {score}/100. Fő hibák: {', '.join(recurring[:3]) if recurring else 'nincs kiemelt'}." if lang == "hu" else f"Last grade: {score}/100. Main issues: {', '.join(recurring[:3]) if recurring else 'none highlighted'}.")
        return {
            "score": score, "rating": rating, "summary": summary, "critique": critique[:10], "action_items": actions[:10],
            "recurring_issues": recurring[:10], "strengths": strengths[:6], "compliance_notes": compliance[:6], "driver_file_note": driver_note,
            "fallback_used": True, "fallback_reason": reason,
        }

    def _validate_grade(self, result: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        score = result.get("score")
        try:
            score = int(round(float(score)))
        except Exception:
            raise ValueError("bad_score")
        score = max(0, min(100, score))
        rating = str(result.get("rating") or "").strip() or ("Értékelve" if self._lang == "hu" else "Graded")
        summary = str(result.get("summary") or "").strip()
        if not summary:
            summary = (f"Pontszám: {score}/100." if self._lang == "hu" else f"Score: {score}/100.")
        dwell_note = "A megállóhelyi állásidő nem került értékelésre." if self._lang == "hu" else "Stop dwell time was not evaluated."
        if ("állásidő" not in summary.lower()) and ("dwell" not in summary.lower()):
            summary = summary.rstrip() + " " + dwell_note

        def _list(key: str, limit: int = 10) -> List[str]:
            v = result.get(key)
            if not isinstance(v, list):
                return []
            out = []
            for x in v:
                s = str(x).strip()
                if s:
                    out.append(s[:300])
            return out[:limit]

        critique = _list("critique", 10)
        action_items = _list("action_items", 10)
        recurring = _list("recurring_issues", 10)
        strengths = _list("strengths", 6)
        compliance = _list("compliance_notes", 6)
        driver_file_note = str(result.get("driver_file_note") or "").strip()[:500]

        def _scrub(items: List[str]) -> List[str]:
            cleaned = []
            for it in items:
                low = it.lower()
                if any(p in low for p in ["állásidő", "dwell time", "túl sokat állt a megálló", "too long at stop"]):
                    continue
                cleaned.append(it)
            return cleaned

        critique = _scrub(critique) or ["Nincs megengedett kritika az adatok alapján." if self._lang == "hu" else "No valid critique from available data."]
        action_items = _scrub(action_items) or ["Tartsa a biztonságos, menetrend szerinti üzemet." if self._lang == "hu" else "Maintain safe, on-time operation."]

        return {
            "score": score,
            "rating": rating[:80],
            "summary": summary[:600],
            "critique": critique,
            "action_items": action_items,
            "recurring_issues": recurring,
            "strengths": strengths,
            "compliance_notes": compliance,
            "driver_file_note": driver_file_note or summary[:300],
            "fallback_used": False,
        }

    async def grade_run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            raw = await self._call("grading", payload)
            result = self._validate_grade(raw, payload)
            self._finalize_debug("grading", payload, result)
            return result
        except Exception as e:
            reason = _format_ai_error(e)
            result = self._fallback_grade(payload, reason=reason)
            self._finalize_debug("grading", payload, result, fallback_reason=reason)
            return result