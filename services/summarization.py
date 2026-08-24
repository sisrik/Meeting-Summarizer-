import json
import logging
import re

from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, RateLimitError

from config import LLM_TIMEOUT_SECONDS, get_openai_api_key, get_summary_model
from prompts.meeting_analysis import MEETING_JSON_SCHEMA, SYSTEM_INSTRUCTIONS, build_user_prompt
from services.errors import AnalysisError, ConfigurationError
from services.openai_client import connection_error_message, create_openai_client

logger = logging.getLogger("meetbrief")

PRIORITY_VALUES = {"high", "medium", "low"}


def _client():
    api_key = get_openai_api_key()
    if not api_key:
        raise ConfigurationError(
            "MeetBrief needs an OpenAI API key before it can analyze a transcript. "
            "Add OPENAI_API_KEY to your .env file and restart the server."
        )
    return create_openai_client(LLM_TIMEOUT_SECONDS)


def analyze_transcript(transcript, original_filename, duration_seconds=None):
    text = (transcript or "").strip()
    if not text:
        raise AnalysisError("There is no transcript to analyze.")

    client = _client()
    messages = [
        {"role": "system", "content": SYSTEM_INSTRUCTIONS},
        {
            "role": "user",
            "content": build_user_prompt(text, original_filename, duration_seconds),
        },
    ]

    model = get_summary_model()
    logger.info("Starting meeting analysis with model %s", model)
    raw = _request_analysis(client, messages, model)
    parsed = parse_analysis_payload(raw)
    return normalize_analysis(parsed)


def _request_analysis(client, messages, model):
    try:
        try:
            response = client.chat.completions.create(
                model=model,
                temperature=0,
                messages=messages,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "meeting_intelligence",
                        "strict": True,
                        "schema": MEETING_JSON_SCHEMA,
                    },
                },
            )
        except APIStatusError as exc:
            if getattr(exc, "status_code", None) not in {400, 404}:
                raise
            logger.warning("Structured output unavailable, retrying with json_object")
            response = client.chat.completions.create(
                model=model,
                temperature=0,
                messages=messages,
                response_format={"type": "json_object"},
            )
        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise AnalysisError("The analysis model returned an empty response.")
        return content
    except AnalysisError:
        raise
    except AuthenticationError:
        raise AnalysisError(
            "OpenAI rejected the API key during analysis. Check OPENAI_API_KEY and try again.",
            status_code=401,
        )
    except RateLimitError:
        raise AnalysisError(
            "The analysis service is rate-limited right now. Wait a moment and try again.",
            status_code=429,
        )
    except APITimeoutError:
        raise AnalysisError(
            "Meeting analysis timed out. Try again in a moment.",
            status_code=504,
        )
    except APIConnectionError as exc:
        logger.warning("Analysis connection error: %s", exc)
        raise AnalysisError(
            connection_error_message(exc, "analyze this meeting"),
            status_code=503,
        )
    except APIStatusError:
        raise AnalysisError("We couldn't analyze this transcript. Please try again.")
    except Exception:
        logger.exception("Unexpected analysis failure")
        raise AnalysisError("We couldn't analyze this transcript. Please try again.")


def parse_analysis_payload(raw):
    if isinstance(raw, dict):
        return raw
    text = (raw or "").strip()
    if not text:
        raise AnalysisError("The analysis model returned empty JSON.")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise AnalysisError("The analysis model returned a response that was not valid JSON.")
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            raise AnalysisError("The analysis model returned a response that was not valid JSON.")


def normalize_analysis(data):
    if not isinstance(data, dict):
        raise AnalysisError("The analysis result was not a JSON object.")

    action_items = []
    for item in _as_list(data.get("action_items")):
        if isinstance(item, str):
            item = {"task": item}
        if not isinstance(item, dict):
            continue
        task = _clean_text(item.get("task"))
        if not task:
            continue
        owner = _clean_text(item.get("owner")) or "Unassigned"
        if owner.lower() in {"unknown", "n/a", "na", "none", "null", "-"}:
            owner = "Unassigned"
        deadline = _clean_text(item.get("deadline")) or "Not specified"
        if deadline.lower() in {"unknown", "n/a", "na", "none", "null", "-"}:
            deadline = "Not specified"
        priority = (_clean_text(item.get("priority")) or "medium").lower()
        if priority not in PRIORITY_VALUES:
            priority = "medium"
        action_items.append(
            {
                "task": task,
                "owner": owner,
                "deadline": deadline,
                "priority": priority,
                "evidence": _clean_text(item.get("evidence")),
            }
        )

    title = _clean_text(data.get("meeting_title")) or "Untitled meeting"
    summary = _clean_text(data.get("executive_summary"))
    if not summary:
        summary = "The transcript did not contain enough information to produce a reliable summary."

    return {
        "meeting_title": title,
        "executive_summary": summary,
        "key_points": _clean_string_list(data.get("key_points")),
        "decisions": _clean_string_list(data.get("decisions")),
        "action_items": action_items,
        "open_questions": _clean_string_list(data.get("open_questions")),
        "follow_up": _clean_text(data.get("follow_up")) or "No follow-up was specified in the transcript.",
    }


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _clean_text(value):
    if value is None:
        return ""
    return str(value).strip()


def _clean_string_list(value):
    items = []
    for item in _as_list(value):
        if isinstance(item, dict):
            text = _clean_text(item.get("text") or item.get("point") or item.get("decision"))
        else:
            text = _clean_text(item)
        if text:
            items.append(text)
    return items
