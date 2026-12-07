"""Non-streaming Chat Completions transport and model configuration."""

import http.client
import json
import math
import os
from string import Formatter
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import yaml

from main.scene_build.load_slots import ROOT

LLM_KEYS = {"endpoint", "model", "api_key_env", "temperature", "timeout", "concurrency", "repeats", "system_prompt"}

MODEL_KEYS = {"endpoint", "model", "api_key_env", "use_legacy_key", "temperature", "timeout",
              "max_retries", "retry_delay", "enable_thinking", "max_tokens", "concurrency", "repeats", "direct"}
LLM_OPTIONAL = MODEL_KEYS | {"user_prompt"}
BASE_PROMPT_FIELDS = {"scene_text", "operational_context"}
GRAPH_PROMPT_FIELDS = {"mission_brief", "vehicle_profile", "instrument_description"}
LEGACY_DEFAULT = ROOT.parents[1] / "search_exp/config/default.yaml"


def load_model_config(path, *, include_api_key=False):
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or set(config) - (MODEL_KEYS | {"api_key"}) or not {"endpoint", "model"} <= config.keys():
        raise ValueError("Model config requires endpoint and model and accepts api_key or api_key_env")
    if "api_key" in config and (not isinstance(config["api_key"], str) or not config["api_key"].strip()):
        raise ValueError("api_key must be a nonempty string")
    if not include_api_key:
        config.pop("api_key", None)
    return config


def resolve_api_key(config, *, model_config=None):
    if model_config is not None and model_config.is_file():
        settings = load_model_config(model_config, include_api_key=True)
        if "api_key" in settings:
            if settings["endpoint"] != config["endpoint"]:
                raise ValueError("The model YAML API key is configured for a different endpoint")
            return settings["api_key"]
    key = os.environ.get(config["api_key_env"])
    if key:
        return key
    if config.get("use_legacy_key") and LEGACY_DEFAULT.is_file():
        legacy = yaml.safe_load(LEGACY_DEFAULT.read_text(encoding="utf-8"))["models"]["llm"]
        if config["endpoint"] == legacy["base_url"].rstrip("/") + "/chat/completions" and config["model"] == legacy["model"]:
            key = os.environ.get(legacy.get("api_key_env") or "") or legacy.get("api_key")
            if key:
                return key
    raise ValueError(f"Missing credential environment variable: {config['api_key_env']}")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_llm(config, for_call=False):
    if not isinstance(config, dict) or not LLM_KEYS <= config.keys() or set(config) - (LLM_KEYS | LLM_OPTIONAL):
        raise ValueError("Unknown or missing batch LLM settings; set api_key in the model YAML")
    for key in ("concurrency", "repeats"):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    if type(config["timeout"]) not in (int, float) or not math.isfinite(config["timeout"]) or config["timeout"] <= 0:
        raise ValueError("timeout must be positive")
    if not isinstance(config["system_prompt"], str) or not config["system_prompt"].strip():
        raise ValueError("system_prompt must not be empty")
    if "user_prompt" in config:
        template = config["user_prompt"]
        if not isinstance(template, str):
            raise ValueError("user_prompt must be a template string")
        fields = [key for _, key, _, _ in Formatter().parse(template) if key is not None]
        if (len(fields) != len(set(fields)) or set(fields) not in
                (BASE_PROMPT_FIELDS, BASE_PROMPT_FIELDS | GRAPH_PROMPT_FIELDS)):
            raise ValueError("user_prompt must contain each required template field exactly once")
        template.format(**dict.fromkeys(fields, ""))
    for key in ("enable_thinking", "use_legacy_key", "direct"):
        if key in config and type(config[key]) is not bool:
            raise ValueError(f"{key} must be boolean")
    for key, minimum in (("max_tokens", 1), ("max_retries", 0)):
        if key in config and (type(config[key]) is not int or config[key] < minimum):
            raise ValueError(f"{key} must be an integer >= {minimum}")
    delay = config.get("retry_delay", 0)
    if type(delay) not in (int, float) or not math.isfinite(delay) or delay < 0:
        raise ValueError("retry_delay must be nonnegative")
    value = config["temperature"]
    if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 2):
        raise ValueError("temperature must be null or within [0, 2]")
    if not isinstance(config["api_key_env"], str) or not config["api_key_env"].isidentifier():
        raise ValueError("api_key_env must name an environment variable")
    if config["endpoint"] is not None:
        if not isinstance(config["endpoint"], str):
            raise ValueError("endpoint must be a URL string")
        endpoint = urlsplit(config["endpoint"])
        if endpoint.scheme not in ("http", "https") or not endpoint.netloc or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
            raise ValueError("endpoint must be an HTTP(S) URL without credentials, query or fragment")
    if for_call:
        if not config["endpoint"] or not isinstance(config["model"], str) or not config["model"].strip():
            raise ValueError("Set an endpoint and model before calling")


def call_model(request, config, key=None):
    key = key or resolve_api_key(config)
    max_retries = config.get("max_retries", 0)
    for attempt in range(max_retries + 1):
        result = _send(request, config, key)
        status = result.get("http_status", 0)
        retryable = result["status"] == "transport_error" or status in (408, 409, 429) or 500 <= status < 600
        if not retryable or attempt == max_retries:
            return dict(result, attempts=attempt + 1)
        time.sleep(config.get("retry_delay", 1.0) * (attempt + 1))


def _send(request, config, key):
    """Return raw transport response even when the model text is malformed."""
    req = Request(config["endpoint"], data=json.dumps(request).encode("utf-8"),
                  headers={"Content-Type": "application/json", "Authorization": "Bearer " + key}, method="POST")
    handlers = [NoRedirect()]
    if config.get("direct"):
        handlers.append(ProxyHandler({}))
    try:
        with build_opener(*handlers).open(req, timeout=config["timeout"]) as response:
            raw = response.read().decode("utf-8").replace(key, "[REDACTED]")
        try:
            value = json.loads(raw)
            content = value["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("Model content is not text")
            usage = value.get("usage") or {}
            tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
            if type(tokens) is not int or tokens < 0:
                tokens = None
            return {"status": "ok", "response": content, "raw_response": raw, "api_input_tokens": tokens}
        except (ValueError, KeyError, IndexError, TypeError):
            return {"status": "invalid_transport_response", "response": None, "raw_response": raw, "api_input_tokens": None}
    except HTTPError as exc:
        try:
            raw = exc.read().decode("utf-8", errors="replace").replace(key, "[REDACTED]")
        except (OSError, http.client.HTTPException):
            raw = None
        finally:
            exc.close()
        return {"status": "http_error", "http_status": exc.code, "raw_response": raw,
                "response": None, "api_input_tokens": None}
    except (URLError, OSError, UnicodeError, http.client.HTTPException):
        return {"status": "transport_error", "response": None, "api_input_tokens": None}
