"""Minimal non-streaming Chat Completions transport; no automatic retries."""

import json
import math
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

LLM_KEYS = {"endpoint", "model", "api_key_env", "temperature", "timeout", "concurrency", "repeats", "system_prompt"}


def validate_llm(config, for_call=False):
    if not isinstance(config, dict) or set(config) != LLM_KEYS:
        raise ValueError("Unknown or missing LLM settings; credentials belong in an environment variable")
    for key in ("concurrency", "repeats"):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if type(config["timeout"]) not in (int, float) or not math.isfinite(config["timeout"]) or config["timeout"] <= 0:
        raise ValueError("timeout must be positive")
    if not isinstance(config["system_prompt"], str) or not config["system_prompt"].strip():
        raise ValueError("system_prompt must not be empty")
    value = config["temperature"]
    if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 2):
        raise ValueError("temperature must be null or within [0, 2]")
    if not isinstance(config["api_key_env"], str) or not config["api_key_env"].isidentifier():
        raise ValueError("api_key_env must name an environment variable")
    if config["endpoint"] is not None:
        endpoint = urlsplit(config["endpoint"])
        if endpoint.scheme not in ("http", "https") or not endpoint.netloc or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
            raise ValueError("endpoint must be an HTTP(S) URL without credentials, query or fragment")
    if for_call:
        if not config["endpoint"] or not isinstance(config["model"], str) or not config["model"].strip():
            raise ValueError("Set an endpoint and model before calling")
        if not os.environ.get(config["api_key_env"]):
            raise ValueError(f"Missing credential environment variable: {config['api_key_env']}")


def call_model(request, config):
    """Return raw transport response even when the model text is malformed."""
    key = os.environ[config["api_key_env"]]
    req = Request(config["endpoint"], data=json.dumps(request).encode("utf-8"),
                  headers={"Content-Type": "application/json", "Authorization": "Bearer " + key}, method="POST")
    try:
        with urlopen(req, timeout=config["timeout"]) as response:
            raw = response.read().decode("utf-8").replace(key, "[REDACTED]")
        try:
            value = json.loads(raw)
            content = value["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("Model content is not text")
            usage = value.get("usage") or {}
            tokens = usage.get("prompt_tokens")
            if type(tokens) is not int or tokens < 0:
                tokens = None
            return {"status": "ok", "response": content, "raw_response": raw, "api_input_tokens": tokens}
        except (ValueError, KeyError, IndexError, TypeError):
            return {"status": "invalid_transport_response", "response": None, "raw_response": raw, "api_input_tokens": None}
    except HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace").replace(key, "[REDACTED]")
        return {"status": "http_error", "http_status": exc.code, "raw_response": raw,
                "response": None, "api_input_tokens": None}
    except (URLError, TimeoutError, OSError, UnicodeError):
        return {"status": "transport_error", "response": None, "api_input_tokens": None}
