
from contextvars import ContextVar

_usage_records = ContextVar("llm_usage_records", default=None)


def start_usage_tracking():
    """Start an isolated usage record for the current request."""
    return _usage_records.set([])


def record_llm_usage(response, model_name):
    """Extract actual token usage from a LangChain response."""
    records = _usage_records.get()

    if records is None:
        return

    usage = getattr(response, "usage_metadata", None) or {}

    if usage:
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
    else:
        metadata = getattr(response, "response_metadata", {}) or {}
        token_usage = metadata.get("token_usage", {})

        input_tokens = token_usage.get(
            "prompt_tokens", 0
        )
        output_tokens = token_usage.get(
            "completion_tokens", 0
        )

    records.append({
        "model": model_name,
        "input_tokens": int(input_tokens or 0),
        "output_tokens": int(output_tokens or 0),
        "total_tokens": int(input_tokens or 0) + int(output_tokens or 0)
    })


def finish_usage_tracking(token):
    """Return usage records and clear request-local state."""
    records = _usage_records.get() or []
    _usage_records.reset(token)
    return records
