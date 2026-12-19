import re
with open("backend/ai_client.py", "r", encoding="utf-8") as fp:
    content = fp.read()

# Fix 2: Add logging for silent coercions in _normalize_ops_result
# We need to add import logging at the top and add logging in the function
# First, add logging import if not present
if "import logging" not in content:
    content = content.replace("import json\nimport re", "import json\nimport re\nimport logging")

# Add logger
if "logger = logging.getLogger" not in content:
    content = content.replace("import httpx", "import httpx\n\nlogger = logging.getLogger(__name__)")

# Fix _normalize_ops_result to log coercions
old_normalize_start = """    def _normalize_ops_result(self, result: Dict[str, Any], *, mode: str) -> Dict[str, Any]:
        next_stops = _normalize_next_stops((result.get("_context_next_stops") or []))
        # Required keys for ops responses: missing/empty => fallback (handled by caller).
        raw_status = result.get("status_tag")
        raw_severity = result.get("severity")
        raw_title = result.get("directive_title")
        raw_message = result.get("dispatch_message")
        status_tag_text = _as_text(raw_status, 40)
        severity_text = _as_text(raw_severity, 20)
        directive_title = _as_text(raw_title, 80)
        dispatch_message = _as_text(raw_message, 1000)"""

new_normalize_start = """    def _normalize_ops_result(self, result: Dict[str, Any], *, mode: str) -> Dict[str, Any]:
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
            logger.debug(f"normalize_ops_result: dispatch_message coerced from {raw_message!r} to {dispatch_message!r}")"""

content = content.replace(old_normalize_start, new_normalize_start)

# Also add logging for other coercions in the function
old_bool_coerce = """        cancels_route = _as_bool(result.get("cancels_route"), False)
        target_stop = result.get("target_stop")
        if isinstance(target_stop, str):
            target_stop = target_stop.strip() or None
        else:
            target_stop = None
        require_user_stop_choice = _as_bool(result.get("require_user_stop_choice"), False)
        requires_follow_up = _as_bool(result.get("requires_follow_up"), False)"""

new_bool_coerce = """        cancels_route_raw = result.get("cancels_route")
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
            logger.debug(f"normalize_ops_result: requires_follow_up coerced from {requires_follow_up_raw!r} to {requires_follow_up!r}")"""

content = content.replace(old_bool_coerce, new_bool_coerce)

# Log follow_up_hint coercion
old_followup = """        follow_up_hint = result.get("follow_up_hint")
        if isinstance(follow_up_hint, str):
            follow_up_hint = follow_up_hint.strip() or None
        else:
            follow_up_hint = None"""

new_followup = """        follow_up_hint = result.get("follow_up_hint")
        if isinstance(follow_up_hint, str):
            follow_up_hint = follow_up_hint.strip() or None
        else:
            if follow_up_hint is not None:
                logger.debug(f"normalize_ops_result: follow_up_hint coerced from {follow_up_hint!r} (type: {type(follow_up_hint).__name__}) to None")
            follow_up_hint = None"""

content = content.replace(old_followup, new_followup)

# Log action_button_label coercion
old_action_btn = """        action_button_label = _as_text(result.get("action_button_label"), 48)
        if not action_button_label:
            action_button_label = "Végrehajtva" if not cancels_route else "Új járat" """

new_action_btn = """        action_button_label_raw = result.get("action_button_label")
        action_button_label = _as_text(action_button_label_raw, 48)
        if action_button_label_raw is not None and action_button_label != str(action_button_label_raw):
            logger.debug(f"normalize_ops_result: action_button_label coerced from {action_button_label_raw!r} to {action_button_label!r}")
        if not action_button_label:
            action_button_label = "Végrehajtva" if not cancels_route else "Új járat" """

content = content.replace(old_action_btn, new_action_btn)

with open("backend/ai_client.py", "w", encoding="utf-8") as fp:
    fp.write(content)
print("AI Fix 2 applied")