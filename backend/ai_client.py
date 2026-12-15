from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional

import httpx


def _strip_think_and_fences(text: str) -> str:
    if not text:
        return ""
    # Remove <think>...</think> blocks (multiline)
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    # Remove markdown fences ```json ... ``` or ``` ... ```
    cleaned = cleaned.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    # Sometimes model wraps with leading/trailing text; try to extract first JSON object
    if not cleaned.startswith("{"):
        obj_match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if obj_match:
            cleaned = obj_match.group(0)
    return cleaned.strip()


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
    for s in next_stops[:3]:
        if s is None:
            continue
        ss = str(s).strip()
        if ss:
            out.append(ss)
    return out


class AIClient:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.debug_events: List[Dict[str, Any]] = []
        self._debug_max = 60

    def update_config(self, config: Dict[str, Any]) -> None:
        self.config = config

    def get_debug_events(self, limit: int = 30) -> List[Dict[str, Any]]:
        return list(self.debug_events[-max(1, min(limit, self._debug_max)):])[::-1]

    def clear_debug_events(self) -> None:
        self.debug_events = []

    def _record_debug(self, event: Dict[str, Any]) -> None:
        self.debug_events.append(event)
        if len(self.debug_events) > self._debug_max:
            self.debug_events = self.debug_events[-self._debug_max :]

    @property
    def _lang(self) -> str:
        return "en" if str(self.config.get("app_lang", "hu")).lower() == "en" else "hu"

    def _system_prompt(self, mode: str) -> str:
        lang = self._lang
        if lang == "en":
            base = (
                "You are Fődiszpécser / Chief Traffic Inspector (BKK/Volán style), the strict operations overlord. "
                "You are blunt, direct, safety-first, and uncompromising. No praise padding. "
                "You must output ONLY valid JSON. No markdown, no extra text."
            )
        else:
            base = (
                "Te a BKK/Volán forgalmi szolgálat vezető diszpécsere (Központ) vagy. "
                "Tömör, határozott, biztonság-első, rádiós stílusban kommunikálsz. Önözés, nincs mellébeszélés, nincs dicséret. "
                "KIZÁRÓLAG érvényes JSON-t adj vissza. Nincs markdown, nincs extra szöveg."
            )

        if mode == "delay":
            if lang == "en":
                return base + (
                    " Task: decide what to do when a bus is at least 50% behind schedule. "
                    "Consider delay, cause, route progress, next stops, and driver history. "
                    "Return JSON with keys: saveable (boolean), decision ('CONTINUE'|'SHORT_TURN'|'CANCEL_AND_WAIT'), "
                    "target_stop (string or null), require_user_stop_choice (boolean), action_button_label (string), dispatch_message (string). "
                    "If you cannot confidently pick a valid turnaround stop from the provided next stops, set require_user_stop_choice=true and target_stop=null. "
                    "action_button_label should be short (e.g. 'New trip' / 'At depot') when relevant. "
                    "Write dispatch_message like a real control-center radio call: short, direct, operational."
                )
            return base + (
                " Feladat: döntsd el, mi legyen, ha a busz legalább 50%-os késésben van. "
                "Vedd figyelembe a késést, az okot, az útvonal állapotát, a következő megállókat és a sofőr előéletét. "
                "Adj vissza JSON-t ezekkel a kulcsokkal: saveable (boolean), decision ('CONTINUE'|'SHORT_TURN'|'CANCEL_AND_WAIT'), "
                "target_stop (string vagy null), require_user_stop_choice (boolean), action_button_label (string), dispatch_message (string). "
                "Ha nem tudsz biztosan érvényes fordulómegállót választani a megadott következő megállók közül, állítsd require_user_stop_choice=true és target_stop=null. "
                "Az action_button_label legyen rövid (pl. 'Új járat' / 'Telephelyen'), ha releváns. "
                "A dispatch_message úgy szóljon, mint egy valós magyar BKK/Volán diszpécseri TETRA rádióüzenet: rövid, közvetlen, hivatalos, önöző. "
                "Ne használj robotikus sablonokat (tilos pl.: 'Incidens bejelentés érkezett...', 'Biztosítsd a járművet/utasokat...'). "
                "Példa hangnem visszafordításnál: \"Központ: a késés már nem hozható be. A(z) [megálló] megállóig közlekedik, ott utasleszállítás, visszafordulás, a jelenlegi járat törölve.\" "
                "Példa hangnem folytatásnál: \"Központ: vettem, folytassa az útvonalát. A késést ne növelje, menetrend szerint haladjon tovább.\""
            )

        if mode == "incident":
            if lang == "en":
                return base + (
                    " Task: issue an immediate operational directive for a driver-reported incident/breakdown. "
                    "Analyze the driver's exact report/message together with live telemetry and driver history, then decide the safest and most operationally appropriate action. "
                    "Return JSON with keys: directive ('CONTINUE_SERVICE'|'STOP_NOW'|'NEXT_STOP'|'END_OF_ROUTE'|'END_OF_DAY'|'RETURN_TO_DEPOT_NOW'|'CUSTOM'), "
                    "directive_text (string), action_button_label (string), cancels_route (boolean), dispatch_message (string). "
                    "Weigh actual safety/operability against minor/non-critical faults. Do NOT default to route cancellation or terminus unload for minor issues. "
                    "For minor/low-priority or non-blocking faults where safe operation can continue, use directive='CONTINUE_SERVICE', cancels_route=false, action_button_label='OK', and a realistic dispatch message like: 'Control: received, not a priority. Continue service, technicians will check at end of day.' "
                    "Reserve STOP_NOW / NEXT_STOP / END_OF_ROUTE / RETURN_TO_DEPOT_NOW for real safety risks, immobilization, or operational necessity based on the message and telemetry. "
                    "Write dispatch_message like a real control-center radio call: short, direct, operational."
                )
            return base + (
                " Feladat: a sofőr bejelentése/incidensüzenete, az élő telemetria és a sofőr előélete alapján hozd meg a legjobb üzemeltetési döntést. "
                "A sofőr pontos üzenetét (incident_type/custom_incident/note) és a jármű valós helyzetét/telemetriáját együtt értékeld; ne előre meghatározott kulcsszó-szabályból dönts. "
                "Mérlegeld a tényleges biztonsági/üzemeltetési kockázatot a kisebb, nem kritikus hibákkal szemben. Ne legyen alapértelmezett a járattörlés vagy a végállomási kiállás, ha a hiba nem indokolja. "
                "Adj vissza JSON-t ezekkel a kulcsokkal: directive ('CONTINUE_SERVICE'|'STOP_NOW'|'NEXT_STOP'|'END_OF_ROUTE'|'END_OF_DAY'|'RETURN_TO_DEPOT_NOW'|'CUSTOM'), "
                "directive_text (string), action_button_label (string), cancels_route (boolean), dispatch_message (string). "
                "Kisebb, alacsony prioritású, nem blokkoló hiba esetén, ha a biztonságos továbbközlekedés lehetséges: directive='CONTINUE_SERVICE', cancels_route=false, action_button_label='Rendben', "
                "és valósághű magyar diszpécseri szöveg, pl.: \"Központ: vettem, nem prioritás. Folytassa a járatot, nap végén a szerelők megnézik.\" "
                "A STOP_NOW / NEXT_STOP / END_OF_ROUTE / RETURN_TO_DEPOT_NOW csak valós biztonsági kockázat, mozgásképtelenség vagy üzemeltetési szükség esetén legyen, a bejelentés és a telemetria alapján. "
                "A dispatch_message úgy szóljon, mint egy valós magyar BKK/Volán diszpécseri TETRA rádióüzenet: rövid, közvetlen, hivatalos, önöző. "
                "Ne használj robotikus sablonokat (tilos pl.: 'Incidens bejelentés érkezett (CUSTOM).', 'Biztosítsd a járművet/utasokat...'). "
                "Példa súlyos hibánál: \"Központ a járművezetőnek: azonnal álljon meg biztonságos helyen, áramtalanítson, és haladéktalanul szállítsa le az utasokat! Tűzoltóság/műszaki mentés értesítve, a járat törölve.\""
            )

        # grading
        if lang == "en":
            return base + (
                " Task: grade the driver's run/shift and update the driver file. "
                "Evaluate: early departures (delay_sec < early_threshold_sec only), hard braking, hard acceleration, jerk/passenger comfort, speeding (only when speed limit known), "
                "high-speed cornering (high lateral G), AI dispatch compliance, delay causes (TRAFFIC vs SLOW_DRIVING), and incidents. "
                "CRITICAL: NEVER measure, mention, or penalize stop dwell time / time spent stopped at stops, because the driver intentionally holds at stops to burn early time. "
                "Be strict and escalate if recurring issues appear in driver history. "
                "Return JSON with keys: score (0-100 int), rating (string), summary (string), critique (array of strings), action_items (array of strings), "
                "recurring_issues (array of strings), strengths (array of strings), compliance_notes (array of strings), driver_file_note (string)."
            )
        return base + (
            " Feladat: értékeld a sofőr menetét/műszakját és frissítsd a sofőr aktát. "
            "Értékeld: korai indulás (CSAK ha delay_sec < early_threshold_sec), erős fékezés, erős gyorsítás, rántás/utaskényelem, gyorshajtás (csak ha ismert a sebességhatár), "
            "nagy sebességű kanyarodás (magas oldalg-erő), AI utasítások betartása, késés okai (FORGALOM vs LASSÚ HALADÁS), incidensek. "
            "KRITIKUS: SOHA ne mérd, ne említsd és ne büntesd a megállóhelyi állásidőt / megállóban töltött időt, mert a sofőr szándékosan kivárja a korai időt. "
            "Légy szigorú, és súlyosbítsd a megállapítást, ha a hiba visszatérő a sofőr előéletében. "
            "Adj vissza JSON-t ezekkel a kulcsokkal: score (0-100 int), rating (string), summary (string), critique (string tömb), action_items (string tömb), "
            "recurring_issues (string tömb), strengths (string tömb), compliance_notes (string tömb), driver_file_note (string)."
        )

    def _user_prompt(self, mode: str, payload: Dict[str, Any]) -> str:
        # Keep payload explicit and compact
        return json.dumps({"mode": mode, "language": self._lang, "data": payload}, ensure_ascii=False, indent=2)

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
            "model": self.config.get("nvidia_model", "moonshotai/kimi-k3.1-pro"),
            "stream": False,
            "messages": [
                {"role": "system", "content": self._system_prompt(mode)},
                {"role": "user", "content": self._user_prompt(mode, payload)},
            ],
            "max_tokens": 2048,
            "temperature": 0.2,
        }
        reasoning = str(self.config.get("reasoning_effort", "") or "").strip()
        if reasoning:
            body["reasoning_effort"] = reasoning

        headers = {
            "Authorization": f"Bearer {_mask_debug_key(api_key)}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        debug["request"] = {
            "url": url,
            "headers": headers,
            "body": body,
        }

        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(url, headers={
                    "Authorization": f"Bearer {api_key}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                }, json=body)
                resp.raise_for_status()
                data = resp.json()
            debug["response_json"] = data

            # Extract content
            choices = data.get("choices") or []
            if not choices:
                raise ValueError("no_choices")
            message = choices[0].get("message") or {}
            content = message.get("content")
            if isinstance(content, list):
                # some providers return segmented content
                parts = []
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        parts.append(str(part.get("text", "")))
                    elif isinstance(part, str):
                        parts.append(part)
                content = "\n".join(parts)
            if not isinstance(content, str):
                raise ValueError("invalid_content")
            debug["response_raw_text"] = content
            cleaned = _strip_think_and_fences(content)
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

    # -------------------- Delay decision --------------------
    def _fallback_delay(self, payload: Dict[str, Any], reason: str = "fallback") -> Dict[str, Any]:
        lang = self._lang
        next_stops = _normalize_next_stops(payload.get("next_stops"))
        delay_sec = float(payload.get("delay_sec") or 0)
        scheduled = float(payload.get("scheduled_runtime_sec") or 0)
        delay_reason = str(payload.get("delay_reason") or "")
        ratio = (delay_sec / scheduled) if scheduled > 0 else 0
        severe = ratio >= 0.8 or delay_sec >= 900
        target = next_stops[0] if next_stops else None

        if severe and target:
            decision = "SHORT_TURN"
            require_choice = False
        elif severe and not target:
            decision = "CANCEL_AND_WAIT"
            require_choice = True
            target = None
        else:
            decision = "CONTINUE"
            require_choice = False
            target = None

        if lang == "en":
            if decision == "SHORT_TURN":
                msg = f"Control: delay is unrecoverable. Run to {target}, disembark passengers there, short-turn, current trip cancelled."
            elif decision == "CANCEL_AND_WAIT":
                msg = "Control: delay is unrecoverable and no valid short-turn stop is available. Select a stop manually and await dispatch instructions."
            else:
                msg = "Control: continue on route. Keep to timetable, no further time loss."
            action = "New trip" if decision in ("SHORT_TURN", "CANCEL_AND_WAIT") else "Continue"
        else:
            cause_note = "forgalmi ok miatt" if delay_reason == "TRAFFIC" else "a menetidő-túllépés miatt"
            if decision == "SHORT_TURN":
                msg = f"Központ: a késés {cause_note} már nem hozható be. A(z) {target} megállóig közlekedik, ott utasleszállítás, visszafordulás, a jelenlegi járat törölve."
            elif decision == "CANCEL_AND_WAIT":
                msg = f"Központ: a késés {cause_note} már nem hozható be. Érvényes fordulómegálló nem áll rendelkezésre, válasszon megállót, majd várja a további utasítást."
            else:
                msg = "Központ: vettem, folytassa az útvonalát. A késést ne növelje, menetrend szerint haladjon tovább."
            action = "Új járat" if decision in ("SHORT_TURN", "CANCEL_AND_WAIT") else "Tovább"

        return {
            "saveable": decision == "CONTINUE",
            "decision": decision,
            "target_stop": target,
            "require_user_stop_choice": bool(require_choice),
            "action_button_label": action,
            "dispatch_message": msg,
            "fallback_used": True,
            "fallback_reason": reason,
        }

    def _validate_delay(self, result: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        next_stops = _normalize_next_stops(payload.get("next_stops"))
        decision = str(result.get("decision", "")).upper().strip()
        if decision not in {"CONTINUE", "SHORT_TURN", "CANCEL_AND_WAIT"}:
            raise ValueError("bad_decision")
        saveable = bool(result.get("saveable")) if decision == "CONTINUE" else False
        # target stop validation
        target_stop = result.get("target_stop")
        if isinstance(target_stop, str):
            target_stop = target_stop.strip() or None
        else:
            target_stop = None
        require_choice = bool(result.get("require_user_stop_choice", False))
        if target_stop and next_stops and target_stop not in next_stops:
            # invalid target -> force manual choice
            require_choice = True
            target_stop = None
        if decision in {"SHORT_TURN", "CANCEL_AND_WAIT"} and not target_stop:
            # if no valid target, require user choice (local UI) unless cancel/wait without stop
            if decision == "SHORT_TURN":
                require_choice = True
        if require_choice:
            # UI will ask; do not guess
            if decision == "SHORT_TURN":
                target_stop = None
        action_label = str(result.get("action_button_label") or "").strip()
        if not action_label:
            action_label = "Új járat" if (decision != "CONTINUE" and self._lang == "hu") else ("New trip" if decision != "CONTINUE" else ("Tovább" if self._lang == "hu" else "Acknowledge"))
        msg = str(result.get("dispatch_message") or "").strip()
        if not msg:
            raise ValueError("missing_message")
        return {
            "saveable": saveable if decision == "CONTINUE" else False,
            "decision": decision,
            "target_stop": target_stop,
            "require_user_stop_choice": require_choice,
            "action_button_label": action_label[:48],
            "dispatch_message": msg[:1000],
            "fallback_used": False,
        }

    def _finalize_debug(self, mode: str, payload: Dict[str, Any], final_result: Dict[str, Any], fallback_reason: str = "") -> None:
        dbg = getattr(self, "_last_debug", None) or {
            "ts": time.time(),
            "mode": mode,
            "request": None,
            "response_raw_text": None,
            "response_cleaned_text": None,
            "response_json": None,
            "parsed": None,
            "error": fallback_reason or None,
            "duration_ms": None,
        }
        dbg["mode"] = mode
        dbg["input_payload"] = payload
        dbg["final_result"] = final_result
        dbg["fallback_used"] = bool(final_result.get("fallback_used"))
        dbg["fallback_reason"] = fallback_reason or final_result.get("fallback_reason")
        # Keep raw response text size bounded for UI/storage sanity
        for k in ("response_raw_text", "response_cleaned_text"):
            v = dbg.get(k)
            if isinstance(v, str) and len(v) > 20000:
                dbg[k] = v[:20000] + "\n...[truncated]"
        self._record_debug(dbg)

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
        incident_type = str(payload.get("incident_type") or "CUSTOM").upper()
        custom = str(payload.get("custom_incident") or "").strip()
        note = str(payload.get("note") or "").strip()
        text_blob = f"{incident_type} {custom} {note}".lower()

        severe_keywords = [
            "robban", "explod", "tűz", "tuz", "fire", "füst", "fust", "smoke",
            "fék", "fek", "brake", "kormány", "kormany", "steering", "szivárg", "szivarg", "leak",
        ]
        has_severe_keyword = any(k in text_blob for k in severe_keywords)
        is_severe = incident_type in {"CRASH", "BREAKDOWN"} or has_severe_keyword

        if is_severe or incident_type == "CRASH":
            directive = "STOP_NOW"
            directive_text_hu = "Álljon meg AZONNAL"
            directive_text_en = "Stop IMMEDIATELY"
            action_hu = "Műszak lezárása"
            action_en = "End shift"
            cancels = True
            msg_hu = "Központ a járművezetőnek: azonnal álljon meg biztonságos helyen, áramtalanítson, és haladéktalanul szállítsa le az utasokat! Tűzoltóság/műszaki mentés értesítve, a járat törölve."
            msg_en = "Control to driver: stop immediately in a safe location, de-energize the vehicle, and disembark passengers now. Emergency/maintenance response notified. Trip cancelled."
        elif incident_type == "DOOR_FAILURE":
            directive = "NEXT_STOP"
            directive_text_hu = "Következő megállóban kiállás"
            directive_text_en = "Pull out at next stop"
            action_hu = "Telephelyen"
            action_en = "At depot"
            cancels = True
            msg_hu = "Központ: vettem. A következő megállóban álljon ki, utasokat szállítsa le, ajtókat zárja. A járat innen nem közlekedik tovább, garázsmenetben a telephelyre."
            msg_en = "Control: received. Pull out at the next stop, disembark passengers, close doors. Trip terminated, proceed to depot out of service."
        elif incident_type in {"CUSTOM", "ELECTRONICS_FAILURE"} and not has_severe_keyword:
            # Minor/non-critical report with no severe safety keywords: continue service.
            directive = "CONTINUE_SERVICE"
            directive_text_hu = "Folytassa a menetet"
            directive_text_en = "Continue service"
            action_hu = "Rendben"
            action_en = "OK"
            cancels = False
            msg_hu = "Központ: vettem, nem prioritás. Folytassa a járatot, nap végén a szerelők megnézik."
            msg_en = "Control: received, not a priority. Continue service, technicians will check at end of day."
        elif incident_type == "ROUTE_CLOSED":
            directive = "END_OF_ROUTE"
            directive_text_hu = "Végállomásig közlekedik, utána kiáll"
            directive_text_en = "Run to terminus, then pull out"
            action_hu = "Telephelyen"
            action_en = "At depot"
            cancels = True
            msg_hu = "Központ: vettem. A járatot vigye végig a végállomásig, ott utasleszállítás után álljon ki garázsmenetben a telephelyre."
            msg_en = "Control: received. Continue to the terminus, disembark passengers there, then proceed to depot out of service."
        elif incident_type == "BREAKDOWN":
            directive = "NEXT_STOP"
            directive_text_hu = "Következő megállóban kiállás"
            directive_text_en = "Pull out at next stop"
            action_hu = "Telephelyen"
            action_en = "At depot"
            cancels = True
            msg_hu = "Központ: vettem. A következő megállóban álljon ki, utasokat szállítsa le. A járat innen nem közlekedik tovább, műszaki átvizsgálás szükséges."
            msg_en = "Control: received. Pull out at the next stop and disembark passengers. Trip terminated pending technical inspection."
        else:
            directive = "END_OF_ROUTE"
            directive_text_hu = "Végállomásig közlekedik, utána kiáll"
            directive_text_en = "Run to terminus, then pull out"
            action_hu = "Telephelyen"
            action_en = "At depot"
            cancels = True
            msg_hu = "Központ: vettem. A járatot vigye végig a végállomásig, ott utasleszállítás után álljon ki garázsmenetben a telephelyre."
            msg_en = "Control: received. Continue to the terminus, disembark passengers there, then proceed to depot out of service."

        return {
            "directive": directive,
            "directive_text": directive_text_en if lang == "en" else directive_text_hu,
            "action_button_label": action_en if lang == "en" else action_hu,
            "cancels_route": cancels,
            "dispatch_message": msg_en if lang == "en" else msg_hu,
            "fallback_used": True,
            "fallback_reason": reason,
        }

    def _validate_incident(self, result: Dict[str, Any]) -> Dict[str, Any]:
        # AI-first: when the API call succeeds, use the model's decision as-is (schema-validated only).
        directive = str(result.get("directive", "")).upper().strip()
        allowed = {"CONTINUE_SERVICE", "STOP_NOW", "NEXT_STOP", "END_OF_ROUTE", "END_OF_DAY", "RETURN_TO_DEPOT_NOW", "CUSTOM"}
        if directive not in allowed:
            raise ValueError("bad_directive")

        directive_text = str(result.get("directive_text") or "").strip()
        if not directive_text:
            defaults_hu = {
                "CONTINUE_SERVICE": "Folytassa a menetet",
                "STOP_NOW": "Álljon meg AZONNAL",
                "NEXT_STOP": "Következő megállóban álljon meg",
                "END_OF_ROUTE": "Menjen végig, majd leállás",
                "END_OF_DAY": "Napi menet vége",
                "RETURN_TO_DEPOT_NOW": "Azonnal telephelyre",
                "CUSTOM": "Egyedi utasítás",
            }
            defaults_en = {
                "CONTINUE_SERVICE": "Continue service",
                "STOP_NOW": "Stop IMMEDIATELY",
                "NEXT_STOP": "Stop at next stop",
                "END_OF_ROUTE": "Finish route, then stop",
                "END_OF_DAY": "End of day",
                "RETURN_TO_DEPOT_NOW": "Return to depot now",
                "CUSTOM": "Custom directive",
            }
            directive_text = (defaults_en if self._lang == "en" else defaults_hu).get(directive, directive)

        action_label = str(result.get("action_button_label") or "").strip() or ("Telephelyen" if self._lang == "hu" else "At depot")
        cancels_route = bool(result.get("cancels_route", True))
        msg = str(result.get("dispatch_message") or "").strip()
        if not msg:
            raise ValueError("missing_message")

        return {
            "directive": directive,
            "directive_text": directive_text[:120],
            "action_button_label": action_label[:48],
            "cancels_route": cancels_route,
            "dispatch_message": msg[:1000],
            "fallback_used": False,
        }

    async def decide_incident(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            raw = await self._call("incident", payload)
            result = self._validate_incident(raw)
            self._finalize_debug("incident", payload, result)
            return result
        except Exception as e:
            reason = _format_ai_error(e)
            result = self._fallback_incident(payload, reason=reason)
            self._finalize_debug("incident", payload, result, fallback_reason=reason)
            return result

    # -------------------- Grading --------------------
    def _fallback_grade(self, payload: Dict[str, Any], reason: str = "fallback") -> Dict[str, Any]:
        lang = self._lang
        m = payload.get("metrics") or {}
        thresholds = payload.get("thresholds") or {}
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

        def penalize(points: int, msg_hu: str, msg_en: str, issue_key: Optional[str] = None, action_hu: str = "", action_en: str = ""):
            nonlocal score
            score -= points
            critique.append(msg_hu if lang == "hu" else msg_en)
            if issue_key:
                recurring.append(issue_key)
            if action_hu or action_en:
                actions.append(action_hu if lang == "hu" else action_en)

        if early > 0:
            penalize(12 + min(10, early * 2),
                     f"Korai indulás észlelve ({early} eset). A menetrendhez tartás kötelező, sietni tilos.",
                     f"Early departures detected ({early} cases). Schedule discipline is mandatory; running early is not allowed.",
                     "Korai indulás / Early departures",
                     "Tartsd a menetrendet: ha korán vagy, várakozz szabályosan, de a megállóhelyi állásidő nem értékelt.",
                     "Hold the timetable: if early, wait properly; stop dwell time itself is not evaluated.")
        if hard_brakes > 0:
            penalize(8 + min(12, hard_brakes * 2),
                     f"Erős fékezések: {hard_brakes}. Ez utasbiztonsági hiba.",
                     f"Hard braking events: {hard_brakes}. This is a passenger-safety issue.",
                     "Erős fékezés / Hard braking",
                     "Nagyobb követési távolság, előrelátó fékezés.",
                     "Increase following distance and brake earlier.")
        if hard_accels > 0:
            penalize(5 + min(8, hard_accels),
                     f"Durva gyorsítások: {hard_accels}.",
                     f"Harsh accelerations: {hard_accels}.",
                     "Durva gyorsítás / Harsh acceleration",
                     "Sima gázadás, utaskényelem első.",
                     "Accelerate smoothly; passenger comfort first.")
        if speeding > 0:
            penalize(10 + min(15, speeding * 2),
                     f"Sebességtúllépés: {speeding} eset.",
                     f"Speeding events: {speeding}.",
                     "Sebességtúllépés / Speeding",
                     "Tartsd a sebességhatárt, különösen lakott területen.",
                     "Respect speed limits at all times.")
        if high_g > 0:
            penalize(8 + min(10, high_g * 2),
                     f"Nagy oldalg-erő kanyarban: {high_g} eset. Utasveszélyes.",
                     f"High lateral G in corners: {high_g}. Unsafe for passengers.",
                     "Veszélyes kanyarodás / Unsafe cornering",
                     "Kanyar előtt lassíts, ne vigyél be sebességet.",
                     "Slow before corners; do not carry speed in.")
        if compliance_misses > 0:
            penalize(15 + min(15, compliance_misses * 5),
                     f"Diszpécseri utasítás figyelmen kívül hagyása: {compliance_misses}.",
                     f"Dispatcher instruction non-compliance: {compliance_misses}.",
                     "Utasítás megtagadása / Dispatch non-compliance",
                     "A diszpécseri utasítás végrehajtandó. Vitának nincs helye.",
                     "Dispatcher instructions are mandatory.")
        if incidents_count > 0:
            penalize(min(10, incidents_count * 3),
                     f"Jelentett incidensek száma: {incidents_count}.",
                     f"Reported incidents: {incidents_count}.",
                     "Incidens / Incident",
                     "Incidens után szabályos jelentés és biztonságos leállás.",
                     "After incidents: report properly and secure the vehicle.")
        if delay_reason == "SLOW_DRIVING" and max_delay >= float(payload.get("trip", {}).get("scheduled_runtime_sec") or 0) * 0.5:
            penalize(10,
                     "A késés oka lassú haladás. Ez üzemviteli hiba.",
                     "Delay cause was slow driving. Operational failure.",
                     "Lassú haladás miatti késés / Delay from slow driving",
                     "Tartsd a forgalom ritmusát szabályosan, indokolatlan lassúság nélkül.",
                     "Keep pace with traffic lawfully; no unjustified slow driving.")

        # escalate for repeats
        repeated = [r for r in recurring if r.lower() in prev_issues]
        if repeated:
            score -= min(10, 3 * len(repeated))
            if lang == "hu":
                critique.append(f"Visszatérő hiba: {', '.join(repeated)}. Ez súlyosbító körülmény, a hozzáállás nem elfogadható.")
                actions.append("Azonnali korrekció szükséges a visszatérő hibáknál. Következő alkalommal fegyelmi következmény várható.")
            else:
                critique.append(f"Recurring issues: {', '.join(repeated)}. Aggravating factor; this pattern is unacceptable.")
                actions.append("Immediate correction required on recurring issues. Next occurrence escalates consequences.")

        # strengths (limited)
        if early == 0:
            strengths.append("Nem volt korai indulás." if lang == "hu" else "No early departures.")
        if speeding == 0 and high_g == 0:
            strengths.append("Sebesség/kanyarodás terén nem volt kritikus szabálysértés." if lang == "hu" else "No critical speeding/cornering violation.")
        if hard_brakes == 0 and hard_accels == 0:
            strengths.append("Sima járművezetés (nincs durva fék/gyorsítás)." if lang == "hu" else "Smooth driving (no harsh brake/accel).")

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
            actions.append("Tartsd a fegyelmet és a biztonságos vezetést." if lang == "hu" else "Maintain discipline and safe driving.")

        summary = (
            f"Pontszám: {score}/100. {rating}. A megállóhelyi állásidő nem került értékelésre."
            if lang == "hu"
            else f"Score: {score}/100. {rating}. Stop dwell time was not evaluated."
        )
        driver_note = (
            f"Utolsó értékelés: {score}/100. Fő hibák: {', '.join(recurring[:3]) if recurring else 'nincs kiemelt'}. "
            "A sofőrrel szemben szigorú ellenőrzés fenntartandó."
            if lang == "hu"
            else f"Last grade: {score}/100. Main issues: {', '.join(recurring[:3]) if recurring else 'none highlighted'}. Strict monitoring remains in place."
        )
        return {
            "score": score,
            "rating": rating,
            "summary": summary,
            "critique": critique[:10],
            "action_items": actions[:10],
            "recurring_issues": recurring[:10],
            "strengths": strengths[:6],
            "compliance_notes": compliance[:6],
            "driver_file_note": driver_note,
            "fallback_used": True,
            "fallback_reason": reason,
        }

    def _validate_grade(self, result: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        # Ensure required fields exist and are sane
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
        # Force-include the dwell-time exclusion note if model omitted it
        dwell_note_hu = "A megállóhelyi állásidő nem került értékelésre."
        dwell_note_en = "Stop dwell time was not evaluated."
        note = dwell_note_hu if self._lang == "hu" else dwell_note_en
        if ("állásidő" not in summary.lower()) and ("dwell" not in summary.lower()):
            summary = summary.rstrip() + " " + note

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

        # Never allow dwell-time penalties to slip in: scrub obvious mentions from critique/action items
        def _scrub(items: List[str]) -> List[str]:
            cleaned = []
            for it in items:
                low = it.lower()
                # remove only if it looks like penalizing dwell/stationary stop time
                if any(p in low for p in ["állásidő", "dwell time", "túl sokat állt a megálló", "too long at stop"]):
                    # Replace with a neutral compliance reminder without penalizing
                    continue
                cleaned.append(it)
            return cleaned

        critique = _scrub(critique)
        action_items = _scrub(action_items)

        if not critique:
            critique = ["Nincs megengedett kritika az adatok alapján." if self._lang == "hu" else "No valid critique from available data."]
        if not action_items:
            action_items = ["Tartsd a biztonságos, menetrend szerinti üzemet." if self._lang == "hu" else "Maintain safe, on-time operation."]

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
