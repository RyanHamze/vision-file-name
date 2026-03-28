import tempfile
import unittest
from pathlib import Path

import bootstrap


class BootstrapPlanningTests(unittest.TestCase):
    def test_auto_provider_prefers_ollama_on_supported_macos(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=10,
            total_memory_gb=16.0,
            free_disk_gb=100.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )

        provider = bootstrap.choose_provider(
            specs,
            "auto",
            ollama_presence=bootstrap.RuntimePresence(installed=False),
            lmstudio_presence=bootstrap.RuntimePresence(installed=False),
        )

        self.assertEqual(provider, "ollama")

    def test_auto_provider_prefers_installed_lmstudio_when_ollama_missing(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=10,
            total_memory_gb=16.0,
            free_disk_gb=100.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )

        provider = bootstrap.choose_provider(
            specs,
            "auto",
            ollama_presence=bootstrap.RuntimePresence(installed=False),
            lmstudio_presence=bootstrap.RuntimePresence(installed=True, path="/Applications/LM Studio.app"),
        )

        self.assertEqual(provider, "lmstudio")

    def test_ollama_plan_on_macos_uses_official_installer_command(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=10,
            total_memory_gb=16.0,
            free_disk_gb=100.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir)
            (project_root / "requirements.txt").write_text("requests\n", encoding="utf-8")
            plan = bootstrap.build_bootstrap_plan(
                specs,
                provider="ollama",
                project_root=project_root,
                ollama_presence=bootstrap.RuntimePresence(installed=False),
                lmstudio_presence=bootstrap.RuntimePresence(installed=False),
            )

        self.assertTrue(plan.supported)
        self.assertEqual(plan.provider, "ollama")
        self.assertIn(bootstrap.OLLAMA_MAC_INSTALL_COMMAND, [action.command for action in plan.provider_actions])

    def test_ollama_plan_on_windows_uses_powershell_installer(self):
        specs = bootstrap.SystemSpecs(
            os_name="Windows",
            os_version="11",
            architecture="AMD64",
            cpu_count=12,
            total_memory_gb=32.0,
            free_disk_gb=250.0,
            gpu_backend="directml",
            gpu_name="RTX 4070",
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir)
            (project_root / "requirements.txt").write_text("requests\n", encoding="utf-8")
            plan = bootstrap.build_bootstrap_plan(
                specs,
                provider="ollama",
                project_root=project_root,
                ollama_presence=bootstrap.RuntimePresence(installed=False),
                lmstudio_presence=bootstrap.RuntimePresence(installed=False),
            )

        self.assertTrue(plan.supported)
        self.assertIn(
            bootstrap.OLLAMA_WINDOWS_INSTALL_COMMAND,
            [action.command for action in plan.provider_actions],
        )

    def test_lmstudio_plan_opens_download_url(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=10,
            total_memory_gb=16.0,
            free_disk_gb=100.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir)
            (project_root / "requirements.txt").write_text("requests\n", encoding="utf-8")
            plan = bootstrap.build_bootstrap_plan(
                specs,
                provider="lmstudio",
                project_root=project_root,
                ollama_presence=bootstrap.RuntimePresence(installed=False),
                lmstudio_presence=bootstrap.RuntimePresence(installed=False),
            )

        self.assertTrue(plan.supported)
        self.assertEqual(plan.provider_actions[0].kind, "url")
        self.assertEqual(plan.provider_actions[0].url, bootstrap.LMSTUDIO_DOWNLOAD_URL)

    def test_low_memory_system_gets_warning(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=8,
            total_memory_gb=4.0,
            free_disk_gb=50.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir)
            (project_root / "requirements.txt").write_text("requests\n", encoding="utf-8")
            plan = bootstrap.build_bootstrap_plan(
                specs,
                provider="ollama",
                project_root=project_root,
                ollama_presence=bootstrap.RuntimePresence(installed=False),
                lmstudio_presence=bootstrap.RuntimePresence(installed=False),
            )

        self.assertTrue(any("less than 8 GB" in warning for warning in plan.warnings))

    def test_ollama_plan_is_not_ready_when_server_or_model_is_missing(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=10,
            total_memory_gb=16.0,
            free_disk_gb=100.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )
        runtime_state = bootstrap.RuntimeState(
            runtime_installed=True,
            runtime_path="/usr/local/bin/ollama",
            server_reachable=False,
            available_models=[],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir)
            (project_root / "requirements.txt").write_text("requests\n", encoding="utf-8")
            plan = bootstrap.build_bootstrap_plan(
                specs,
                provider="ollama",
                project_root=project_root,
                ollama_presence=bootstrap.RuntimePresence(installed=True, path="/usr/local/bin/ollama"),
                lmstudio_presence=bootstrap.RuntimePresence(installed=False),
                runtime_state=runtime_state,
                selected_model="llava",
            )

        self.assertFalse(plan.ready_to_rename)
        self.assertTrue(any("Start the Ollama server" in step for step in plan.manual_steps))
        self.assertTrue(any("llava" in step for step in plan.manual_steps))

    def test_ollama_plan_is_ready_when_endpoint_and_model_are_available(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=10,
            total_memory_gb=16.0,
            free_disk_gb=100.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )
        runtime_state = bootstrap.RuntimeState(
            runtime_installed=True,
            runtime_path="/usr/local/bin/ollama",
            server_reachable=True,
            available_models=["llava"],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir)
            (project_root / "requirements.txt").write_text("requests\n", encoding="utf-8")
            plan = bootstrap.build_bootstrap_plan(
                specs,
                provider="ollama",
                project_root=project_root,
                ollama_presence=bootstrap.RuntimePresence(installed=True, path="/usr/local/bin/ollama"),
                lmstudio_presence=bootstrap.RuntimePresence(installed=False),
                runtime_state=runtime_state,
                selected_model="llava",
            )

        self.assertTrue(plan.ready_to_rename)

    def test_lmstudio_plan_is_not_ready_when_selected_model_is_missing(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=10,
            total_memory_gb=16.0,
            free_disk_gb=100.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )
        runtime_state = bootstrap.RuntimeState(
            runtime_installed=True,
            runtime_path="/Applications/LM Studio.app",
            server_reachable=True,
            available_models=["some-other-model"],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir)
            (project_root / "requirements.txt").write_text("requests\n", encoding="utf-8")
            plan = bootstrap.build_bootstrap_plan(
                specs,
                provider="lmstudio",
                project_root=project_root,
                ollama_presence=bootstrap.RuntimePresence(installed=False),
                lmstudio_presence=bootstrap.RuntimePresence(installed=True, path="/Applications/LM Studio.app"),
                runtime_state=runtime_state,
                selected_model="llama3.1-11b-vision-instruct",
            )

        self.assertFalse(plan.ready_to_rename)
        self.assertTrue(any("llama3.1-11b-vision-instruct" in step for step in plan.manual_steps))

    def test_low_resource_auto_provider_falls_back_to_lmstudio(self):
        specs = bootstrap.SystemSpecs(
            os_name="Darwin",
            os_version="14.5",
            architecture="arm64",
            cpu_count=8,
            total_memory_gb=4.0,
            free_disk_gb=10.0,
            gpu_backend="metal",
            gpu_name="Apple Silicon",
        )

        provider = bootstrap.choose_provider(
            specs,
            "auto",
            ollama_presence=bootstrap.RuntimePresence(installed=False),
            lmstudio_presence=bootstrap.RuntimePresence(installed=False),
        )

        self.assertEqual(provider, "lmstudio")


if __name__ == "__main__":
    unittest.main()
