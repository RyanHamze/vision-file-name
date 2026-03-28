import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from PIL import Image


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "image_processor.py"


class CliIntegrationTests(unittest.TestCase):
    def run_cli(self, *args, input_text=None, env=None):
        merged_env = os.environ.copy()
        if env:
            merged_env.update(env)
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *args],
            input=input_text,
            text=True,
            capture_output=True,
            env=merged_env,
        )

    def start_fake_server(self, response_content="red_test_object"):
        captured_requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8")
                captured_requests.append(
                    {
                        "path": self.path,
                        "headers": dict(self.headers.items()),
                        "json": json.loads(raw_body),
                    }
                )

                payload = json.dumps(
                    {"choices": [{"message": {"content": response_content}}]}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format, *args):
                return

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 1)

        return server, captured_requests

    def test_dry_run_help_explains_api_calls(self):
        result = self.run_cli("--help")

        self.assertEqual(result.returncode, 0)
        self.assertIn("Still calls the API", result.stdout)

    def test_exit_code_is_nonzero_when_processing_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "sample.png"
            Image.new("RGB", (10, 10), color="red").save(image_path)

            result = self.run_cli(
                "-d",
                temp_dir,
                "--dry-run",
                "-y",
                "--api-base-url",
                "http://127.0.0.1:9/v1",
            )

        combined_output = result.stdout + result.stderr

        self.assertEqual(result.returncode, 1)
        self.assertIn("Simulated Failures", combined_output)

    def test_successful_rename_with_openai_compatible_local_server(self):
        server, captured_requests = self.start_fake_server("orange_box_label")

        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "sample.png"
            renamed_path = Path(temp_dir) / "sample_IMGSCAN_orange_box_label.png"
            Image.new("RGB", (10, 10), color="orange").save(image_path)

            result = self.run_cli(
                "-d",
                temp_dir,
                "-y",
                "--api-base-url",
                f"http://127.0.0.1:{server.server_port}/v1",
                "--model",
                "llava:latest",
            )

            self.assertEqual(result.returncode, 0)
            self.assertFalse(image_path.exists())
            self.assertTrue(renamed_path.exists())

        self.assertEqual(len(captured_requests), 1)
        self.assertEqual(captured_requests[0]["path"], "/v1/chat/completions")
        self.assertEqual(captured_requests[0]["json"]["model"], "llava:latest")

    def test_cli_uses_bootstrap_runtime_defaults_when_configured(self):
        server, captured_requests = self.start_fake_server("green_box_label")

        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "sample.png"
            renamed_path = Path(temp_dir) / "sample_IMGSCAN_green_box_label.png"
            config_path = Path(temp_dir) / "runtime-config.json"
            Image.new("RGB", (10, 10), color="green").save(image_path)
            config_path.write_text(
                json.dumps(
                    {
                        "api_base_url": f"http://127.0.0.1:{server.server_port}/v1",
                        "model": "llava:bootstrap-default",
                    }
                ),
                encoding="utf-8",
            )

            result = self.run_cli(
                "-d",
                temp_dir,
                "-y",
                env={"VISION_FILE_NAME_CONFIG_PATH": str(config_path)},
            )

            self.assertEqual(result.returncode, 0)
            self.assertFalse(image_path.exists())
            self.assertTrue(renamed_path.exists())

        self.assertEqual(len(captured_requests), 1)
        self.assertEqual(captured_requests[0]["json"]["model"], "llava:bootstrap-default")

    def test_confirmation_accepts_yes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            result = self.run_cli("-d", temp_dir, "--dry-run", input_text="yes\n")

        combined_output = result.stdout + result.stderr

        self.assertEqual(result.returncode, 0)
        self.assertNotIn("Operation cancelled by user.", combined_output)
        self.assertIn("No processable image files found.", combined_output)


if __name__ == "__main__":
    unittest.main()
