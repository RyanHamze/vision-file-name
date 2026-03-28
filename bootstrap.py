import argparse
import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import webbrowser
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from runtime_config import save_runtime_defaults


PROJECT_ROOT = Path(__file__).resolve().parent
REQUIREMENTS_PATH = PROJECT_ROOT / "requirements.txt"
VENV_PATH = PROJECT_ROOT / ".venv"
LMSTUDIO_DOWNLOAD_URL = "https://model.lmstudio.ai/download/"
OLLAMA_MAC_INSTALL_COMMAND = "curl -fsSL https://ollama.com/install.sh | sh"
OLLAMA_WINDOWS_INSTALL_COMMAND = (
    'powershell -NoProfile -ExecutionPolicy Bypass -Command '
    '"irm https://ollama.com/install.ps1 | iex"'
)
DEFAULT_LMSTUDIO_API_BASE_URL = "http://127.0.0.1:1234/v1"
DEFAULT_OLLAMA_API_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_LMSTUDIO_MODEL = "llama3.1-11b-vision-instruct"
DEFAULT_OLLAMA_MODEL = "llava"


@dataclass
class SystemSpecs:
    os_name: str
    os_version: str
    architecture: str
    cpu_count: int
    total_memory_gb: float
    free_disk_gb: float
    gpu_backend: str | None = None
    gpu_name: str | None = None


@dataclass
class RuntimePresence:
    installed: bool
    path: str | None = None
    version: str | None = None


@dataclass
class BootstrapAction:
    kind: str
    description: str
    command: str | None = None
    url: str | None = None


@dataclass
class BootstrapPlan:
    provider: str
    supported: bool
    api_base_url: str | None = None
    selected_model: str | None = None
    ready_to_rename: bool = False
    workspace_actions: list[BootstrapAction] = field(default_factory=list)
    provider_actions: list[BootstrapAction] = field(default_factory=list)
    manual_steps: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class RuntimeState:
    runtime_installed: bool
    runtime_path: str | None = None
    runtime_version: str | None = None
    server_reachable: bool = False
    available_models: list[str] = field(default_factory=list)


def round_gb(byte_count):
    return round(byte_count / (1024 ** 3), 1)


def get_total_memory_bytes():
    system = platform.system()

    if system == "Darwin":
        output = subprocess.check_output(
            ["sysctl", "-n", "hw.memsize"],
            text=True,
        ).strip()
        return int(output)

    if system == "Windows":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        memory_status = MEMORYSTATUSEX()
        memory_status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory_status)):
            raise OSError("GlobalMemoryStatusEx failed")
        return int(memory_status.ullTotalPhys)

    if hasattr(os, "sysconf"):
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return int(pages * page_size)

    raise RuntimeError("Unable to determine total system memory on this platform")


def detect_gpu_details():
    system = platform.system()
    architecture = platform.machine() or "unknown"

    if system == "Darwin":
        if architecture == "arm64":
            return "metal", "Apple Silicon"
        return "metal", "Mac GPU"

    if system == "Windows":
        try:
            result = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | "
                    "Select-Object -First 1 Name | ConvertTo-Json -Compress",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode == 0 and result.stdout.strip():
                payload = json.loads(result.stdout)
                name = payload.get("Name")
                if name:
                    return "directml", name
        except (OSError, json.JSONDecodeError):
            pass
        return "directml", "Windows GPU"

    return None, None


def detect_system_specs(project_root=PROJECT_ROOT):
    usage = shutil.disk_usage(project_root)
    os_name = platform.system()
    os_version = (
        platform.mac_ver()[0]
        if os_name == "Darwin"
        else platform.win32_ver()[1] or platform.release()
    )
    gpu_backend, gpu_name = detect_gpu_details()

    return SystemSpecs(
        os_name=os_name,
        os_version=os_version,
        architecture=platform.machine() or "unknown",
        cpu_count=os.cpu_count() or 1,
        total_memory_gb=round_gb(get_total_memory_bytes()),
        free_disk_gb=round_gb(usage.free),
        gpu_backend=gpu_backend,
        gpu_name=gpu_name,
    )


def detect_binary(binary_name):
    binary_path = shutil.which(binary_name)
    if not binary_path:
        return RuntimePresence(installed=False)

    version = None
    try:
        result = subprocess.run(
            [binary_path, "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        version = (result.stdout or result.stderr).strip() or None
    except OSError:
        version = None

    return RuntimePresence(installed=True, path=binary_path, version=version)


def detect_lmstudio():
    system = platform.system()
    candidates = []

    if system == "Darwin":
        candidates = [
            Path("/Applications/LM Studio.app"),
            Path.home() / "Applications" / "LM Studio.app",
        ]
    elif system == "Windows":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            candidates.append(Path(local_app_data) / "Programs" / "LM Studio" / "LM Studio.exe")

    for candidate in candidates:
        if candidate.exists():
            return RuntimePresence(installed=True, path=str(candidate))

    return RuntimePresence(installed=False)


def get_provider_api_base_url(provider):
    if provider == "ollama":
        return DEFAULT_OLLAMA_API_BASE_URL
    if provider == "lmstudio":
        return DEFAULT_LMSTUDIO_API_BASE_URL
    raise ValueError(f"Unsupported provider: {provider}")


def fetch_openai_models(api_base_url, timeout_seconds=2):
    request = Request(f"{api_base_url.rstrip('/')}/models", method="GET")

    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError, ValueError):
        return False, []

    data = payload.get("data", [])
    models = [
        item.get("id")
        for item in data
        if isinstance(item, dict) and item.get("id")
    ]
    return True, models


def detect_runtime_state(provider, ollama_presence=None, lmstudio_presence=None, api_base_url=None):
    ollama_presence = ollama_presence or detect_binary("ollama")
    lmstudio_presence = lmstudio_presence or detect_lmstudio()
    api_base_url = api_base_url or get_provider_api_base_url(provider)

    if provider == "ollama":
        server_reachable, available_models = fetch_openai_models(api_base_url)
        return RuntimeState(
            runtime_installed=ollama_presence.installed,
            runtime_path=ollama_presence.path,
            runtime_version=ollama_presence.version,
            server_reachable=server_reachable,
            available_models=available_models,
        )

    if provider == "lmstudio":
        server_reachable, available_models = fetch_openai_models(api_base_url)
        return RuntimeState(
            runtime_installed=lmstudio_presence.installed,
            runtime_path=lmstudio_presence.path,
            runtime_version=lmstudio_presence.version,
            server_reachable=server_reachable,
            available_models=available_models,
        )

    raise ValueError(f"Unsupported provider: {provider}")


def get_venv_python_path(project_root=PROJECT_ROOT):
    if platform.system() == "Windows":
        return project_root / ".venv" / "Scripts" / "python.exe"
    return project_root / ".venv" / "bin" / "python"


def build_workspace_actions(project_root=PROJECT_ROOT):
    venv_path = project_root / ".venv"
    venv_python = get_venv_python_path(project_root)
    actions = []

    if not venv_path.exists():
        actions.append(
            BootstrapAction(
                kind="command",
                description="Create a project virtual environment.",
                command=f'"{sys.executable}" -m venv "{venv_path}"',
            )
        )
    else:
        actions.append(
            BootstrapAction(
                kind="note",
                description=f"Reuse the existing virtual environment at {venv_path}.",
            )
        )

    actions.append(
        BootstrapAction(
            kind="command",
            description="Install or update the Python dependencies for this repo.",
            command=f'"{venv_python}" -m pip install -r "{project_root / "requirements.txt"}"',
        )
    )
    return actions


def choose_provider(specs, provider, ollama_presence=None, lmstudio_presence=None):
    if provider != "auto":
        return provider

    ollama_presence = ollama_presence or detect_binary("ollama")
    lmstudio_presence = lmstudio_presence or detect_lmstudio()

    if lmstudio_presence.installed and not ollama_presence.installed:
        return "lmstudio"
    if ollama_presence.installed and not lmstudio_presence.installed:
        return "ollama"
    if specs.total_memory_gb < 8 or specs.free_disk_gb < 20:
        return "lmstudio"
    if specs.gpu_backend in {"metal", "directml", "cuda"} and specs.os_name in {"Darwin", "Windows"}:
        return "ollama"
    if specs.os_name in {"Darwin", "Windows"}:
        return "ollama"

    return "lmstudio"


def recommend_model(specs, provider):
    if provider == "ollama":
        return DEFAULT_OLLAMA_MODEL
    if provider == "lmstudio":
        return DEFAULT_LMSTUDIO_MODEL
    raise ValueError(f"Unsupported provider: {provider}")


def build_bootstrap_plan(
    specs,
    provider="auto",
    project_root=PROJECT_ROOT,
    ollama_presence=None,
    lmstudio_presence=None,
    runtime_state=None,
    selected_model=None,
):
    provider = choose_provider(specs, provider, ollama_presence, lmstudio_presence)
    ollama_presence = ollama_presence or detect_binary("ollama")
    lmstudio_presence = lmstudio_presence or detect_lmstudio()
    api_base_url = get_provider_api_base_url(provider)
    selected_model = selected_model if selected_model is not None else recommend_model(specs, provider)
    runtime_state = runtime_state or detect_runtime_state(
        provider,
        ollama_presence=ollama_presence,
        lmstudio_presence=lmstudio_presence,
        api_base_url=api_base_url,
    )
    plan = BootstrapPlan(
        provider=provider,
        supported=specs.os_name in {"Darwin", "Windows"},
        api_base_url=api_base_url,
        selected_model=selected_model,
        workspace_actions=build_workspace_actions(project_root),
    )

    if specs.total_memory_gb < 8:
        plan.warnings.append(
            "This machine has less than 8 GB of RAM; local vision models may struggle or require very small quantizations."
        )
    if specs.free_disk_gb < 20:
        plan.warnings.append(
            "Less than 20 GB of free disk space is available; local models and downloads may not fit comfortably."
        )

    if provider == "ollama":
        if specs.os_name not in {"Darwin", "Windows"}:
            plan.supported = False
            plan.warnings.append("Automated Ollama provisioning is only supported on macOS and Windows.")
            return plan

        if runtime_state.runtime_installed:
            description = f"Ollama is already installed at {runtime_state.runtime_path}."
            if runtime_state.runtime_version:
                description += f" Version: {runtime_state.runtime_version}"
            plan.provider_actions.append(BootstrapAction(kind="note", description=description))
        elif specs.os_name == "Darwin":
            plan.provider_actions.append(
                BootstrapAction(
                    kind="command",
                    description="Install Ollama using the official macOS installer script.",
                    command=OLLAMA_MAC_INSTALL_COMMAND,
                )
            )
        else:
            plan.provider_actions.append(
                BootstrapAction(
                    kind="command",
                    description="Install Ollama using the official Windows PowerShell installer.",
                    command=OLLAMA_WINDOWS_INSTALL_COMMAND,
                )
            )

        if runtime_state.runtime_installed and not runtime_state.server_reachable:
            plan.provider_actions.append(
                BootstrapAction(
                    kind="command",
                    description="Start the local Ollama server.",
                    command=f'"{runtime_state.runtime_path or "ollama"}" serve',
                )
            )

        if (
            runtime_state.runtime_installed
            and selected_model
            and selected_model not in runtime_state.available_models
        ):
            plan.provider_actions.append(
                BootstrapAction(
                    kind="command",
                    description=f"Pull the recommended Ollama vision model ({selected_model}).",
                    command=f'"{runtime_state.runtime_path or "ollama"}" pull "{selected_model}"',
                )
            )

        if not runtime_state.runtime_installed:
            plan.manual_steps.append("Install Ollama on this machine.")
        if runtime_state.runtime_installed and not runtime_state.server_reachable:
            plan.manual_steps.append("Start the Ollama server so the /v1 endpoint becomes reachable.")
        if selected_model and selected_model not in runtime_state.available_models:
            plan.manual_steps.append(f"Ensure the Ollama model `{selected_model}` is available locally.")

        plan.ready_to_rename = (
            runtime_state.runtime_installed
            and runtime_state.server_reachable
            and (not selected_model or selected_model in runtime_state.available_models)
        )

        plan.notes.extend(
            [
                f"Use the Ollama API endpoint at {api_base_url}.",
                "Use a vision-capable Ollama model when running image renaming.",
            ]
        )
        return plan

    if provider == "lmstudio":
        if runtime_state.runtime_installed:
            plan.provider_actions.append(
                BootstrapAction(
                    kind="note",
                    description=f"LM Studio is already installed at {runtime_state.runtime_path}.",
                )
            )
        else:
            plan.provider_actions.append(
                BootstrapAction(
                    kind="url",
                    description="Open the official LM Studio download page.",
                    url=LMSTUDIO_DOWNLOAD_URL,
                )
            )

        if not runtime_state.runtime_installed:
            plan.manual_steps.append("Install LM Studio from the official download page.")
        if runtime_state.runtime_installed and not runtime_state.server_reachable:
            plan.manual_steps.append("Start the LM Studio local server from the Developer tab.")
        if runtime_state.runtime_installed and not runtime_state.available_models:
            plan.manual_steps.append("Load a vision-capable model in LM Studio before running the renamer.")
        elif selected_model and runtime_state.available_models and selected_model not in runtime_state.available_models:
            plan.manual_steps.append(
                f"Load the requested LM Studio model `{selected_model}`, or update image_processor.py to use an available model."
            )

        plan.ready_to_rename = (
            runtime_state.runtime_installed
            and runtime_state.server_reachable
            and (not selected_model or selected_model in runtime_state.available_models)
        )

        plan.notes.extend(
            [
                "After installing LM Studio, start the local server from the Developer tab.",
                f"Keep the API endpoint at {api_base_url} and load a vision-capable model.",
            ]
        )
        return plan

    raise ValueError(f"Unsupported provider: {provider}")


def ensure_virtualenv(project_root=PROJECT_ROOT):
    venv_path = project_root / ".venv"
    if not venv_path.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv_path)], check=True)
    return get_venv_python_path(project_root)


def install_requirements(project_root=PROJECT_ROOT):
    venv_python = ensure_virtualenv(project_root)
    subprocess.run(
        [str(venv_python), "-m", "pip", "install", "-r", str(project_root / "requirements.txt")],
        check=True,
    )


def wait_for_provider_endpoint(api_base_url, timeout_seconds=20):
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        server_reachable, available_models = fetch_openai_models(api_base_url)
        if server_reachable:
            return True, available_models
        time.sleep(1)
    return False, []


def start_ollama_server(binary_path, api_base_url):
    try:
        subprocess.Popen(
            [binary_path, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return False, []

    return wait_for_provider_endpoint(api_base_url)


def apply_bootstrap_plan(plan, project_root=PROJECT_ROOT):
    install_requirements(project_root)

    if plan.provider == "ollama":
        presence = detect_binary("ollama")

        if not presence.installed:
            install_command = (
                OLLAMA_MAC_INSTALL_COMMAND
                if platform.system() == "Darwin"
                else OLLAMA_WINDOWS_INSTALL_COMMAND
            )
            subprocess.run(install_command, shell=True, check=True)
            presence = detect_binary("ollama")

        if presence.installed:
            server_reachable, available_models = fetch_openai_models(plan.api_base_url)
            if not server_reachable:
                server_reachable, available_models = start_ollama_server(
                    presence.path or "ollama",
                    plan.api_base_url,
                )

            if plan.selected_model and plan.selected_model not in available_models:
                subprocess.run(
                    [presence.path or "ollama", "pull", plan.selected_model],
                    check=True,
                )
                server_reachable, available_models = wait_for_provider_endpoint(plan.api_base_url)

        return build_bootstrap_plan(
            detect_system_specs(project_root),
            provider=plan.provider,
            project_root=project_root,
            ollama_presence=presence,
            lmstudio_presence=detect_lmstudio(),
            selected_model=plan.selected_model,
        )

    if plan.provider == "lmstudio":
        presence = detect_lmstudio()
        if not presence.installed:
            webbrowser.open(LMSTUDIO_DOWNLOAD_URL)

        return build_bootstrap_plan(
            detect_system_specs(project_root),
            provider=plan.provider,
            project_root=project_root,
            ollama_presence=detect_binary("ollama"),
            lmstudio_presence=detect_lmstudio(),
            selected_model=plan.selected_model,
        )

    raise ValueError(f"Unsupported provider: {plan.provider}")


def render_specs(specs):
    return [
        f"OS: {specs.os_name} {specs.os_version}",
        f"Architecture: {specs.architecture}",
        f"CPU Cores: {specs.cpu_count}",
        f"Memory (GB): {specs.total_memory_gb}",
        f"Free Disk (GB): {specs.free_disk_gb}",
        f"GPU Backend: {specs.gpu_backend or 'unknown'}",
        f"GPU Name: {specs.gpu_name or 'unknown'}",
    ]


def render_plan(plan):
    lines = [
        f"Provider Plan: {plan.provider}",
        f"Supported: {plan.supported}",
        "",
        "Workspace Actions:",
    ]

    lines.append(f"API Base URL: {plan.api_base_url}")
    lines.append(f"Selected Model: {plan.selected_model or 'not selected'}")
    lines.append(f"Ready To Rename: {plan.ready_to_rename}")

    for action in plan.workspace_actions:
        lines.append(f"- {action.description}")
        if action.command:
            lines.append(f"  Command: {action.command}")

    lines.append("")
    lines.append("Provider Actions:")
    for action in plan.provider_actions:
        lines.append(f"- {action.description}")
        if action.command:
            lines.append(f"  Command: {action.command}")
        if action.url:
            lines.append(f"  URL: {action.url}")

    if plan.notes:
        lines.append("")
        lines.append("Notes:")
        lines.extend(f"- {note}" for note in plan.notes)

    if plan.manual_steps:
        lines.append("")
        lines.append("Manual Steps:")
        lines.extend(f"- {step}" for step in plan.manual_steps)

    if plan.warnings:
        lines.append("")
        lines.append("Warnings:")
        lines.extend(f"- {warning}" for warning in plan.warnings)

    return "\n".join(lines)


def to_json_payload(specs, plan):
    return json.dumps(
        {
            "system_specs": asdict(specs),
            "plan": asdict(plan),
        },
        indent=2,
    )


def confirm_apply():
    response = input("Apply bootstrap actions? (y/N): ").strip().lower()
    return response in {"y", "yes"}


def main():
    parser = argparse.ArgumentParser(
        description="Detect system specs and plan or apply a local LM Studio / Ollama bootstrap for this repo."
    )
    parser.add_argument(
        "--provider",
        choices=["auto", "ollama", "lmstudio"],
        default="auto",
        help="Choose which local runtime to provision or prepare for.",
    )
    parser.add_argument(
        "--model",
        help="Override the provider-specific model that bootstrap should validate or pull.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute the planned bootstrap actions after showing the plan.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the detected system specs and bootstrap plan as JSON.",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Skip the final confirmation prompt when used with --apply.",
    )
    args = parser.parse_args()

    specs = detect_system_specs(PROJECT_ROOT)
    plan = build_bootstrap_plan(
        specs,
        provider=args.provider,
        project_root=PROJECT_ROOT,
        selected_model=args.model,
    )

    if args.json and not args.apply:
        print(to_json_payload(specs, plan))
    elif not args.json:
        print("Detected System Specs:")
        for line in render_specs(specs):
            print(f"- {line}")
        print()
        print(render_plan(plan))

    if not args.apply:
        return 0

    if not plan.supported:
        print("Bootstrap plan is not supported on this machine.", file=sys.stderr)
        return 1

    if not args.yes and not confirm_apply():
        print("Bootstrap cancelled.")
        return 0

    updated_plan = apply_bootstrap_plan(plan, PROJECT_ROOT)
    updated_specs = detect_system_specs(PROJECT_ROOT)
    save_runtime_defaults(
        provider=updated_plan.provider,
        api_base_url=updated_plan.api_base_url,
        model=updated_plan.selected_model,
    )

    if args.json:
        print(to_json_payload(updated_specs, updated_plan))
    else:
        print()
        print("Post-Apply Status:")
        print(render_plan(updated_plan))

    if updated_plan.ready_to_rename:
        print("Bootstrap complete. The local vision runtime is ready for image renaming.")
        return 0

    print("Bootstrap actions finished, but manual steps remain before image renaming is ready.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
