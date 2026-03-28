import json
import os
from pathlib import Path


CONFIG_ENV_VAR = "VISION_FILE_NAME_CONFIG_PATH"
DEFAULT_CONFIG_FILENAME = ".vision-file-name.local.json"
PROJECT_ROOT = Path(__file__).resolve().parent


def get_config_path():
    override = os.environ.get(CONFIG_ENV_VAR)
    if override:
        return Path(override).expanduser()
    return PROJECT_ROOT / DEFAULT_CONFIG_FILENAME


def load_runtime_defaults():
    config_path = get_config_path()
    if not config_path.exists():
        return {}

    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    if not isinstance(payload, dict):
        return {}

    defaults = {}
    for key in ("provider", "api_base_url", "model"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            defaults[key] = value.strip()

    return defaults


def save_runtime_defaults(provider=None, api_base_url=None, model=None):
    config_path = get_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    payload = {}
    if provider:
        payload["provider"] = provider
    if api_base_url:
        payload["api_base_url"] = api_base_url
    if model:
        payload["model"] = model

    config_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return config_path
