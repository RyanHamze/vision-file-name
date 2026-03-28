# Vision File Name: Automatic Image Tagger & Renamer

[![GitHub Repo](https://img.shields.io/badge/GitHub-Vision%20File%20Name-blue?logo=github)](https://github.com/rogu3bear/vision-file-name)

**Version:** v0.3.0

---

## Overview

**Vision File Name** is a command-line tool that scans directories for images, sends them to a local OpenAI-compatible vision endpoint such as LM Studio or Ollama, generates concise descriptive keywords, and renames the image files accordingly. This streamlines image organization, searchability, and dataset preparation.

---

## Features

- **Recursive Directory Scanning:** Processes all images in a target directory and its subdirectories.
- **Flexible Image Format Support:** Handles PNG, JPG, JPEG, WEBP, and GIF files.
- **LM Studio / Ollama Integration:** Works with local vision models exposed through LM Studio or Ollama's OpenAI-compatible endpoints.
- **Configurable Prompts & Naming Schemes:** Choose how files are renamed and how keywords are generated.
- **Dry-Run & Verbose Modes:** Preview changes and get detailed logs before making modifications.
- **Progress Bar:** Visual feedback for large batches.
- **Robust Error Handling:** Skips problematic files, avoids overwrites, and provides clear error messages.
- **Interactive or Scriptable:** Use interactively (with path completion) or fully via CLI arguments.

---

## Quick Start

### 1. Clone the Repository

```bash
git clone https://github.com/rogu3bear/vision-file-name.git
cd vision-file-name
```

### 2. Bootstrap the Machine and Repo (Recommended)

```bash
python3 bootstrap.py --provider auto
```

This inspects the current machine, reports CPU / memory / disk details, prepares a plan for a local runtime, and shows the repo dependency bootstrap steps.
On Windows, replace `python3` with `py -3` in the bootstrap commands below.

- `--provider auto` now considers the current machine, installed runtimes, memory/disk thresholds, and local GPU backend before choosing a provider.
- Use `python3 bootstrap.py --provider ollama --apply` to create `.venv`, install Python dependencies, install Ollama if needed, start the local server when possible, and pull the selected model when Ollama is available.
- Use `python3 bootstrap.py --provider lmstudio --apply` to create `.venv`, install Python dependencies, and open the official LM Studio download page if LM Studio is not already installed.
- Use `python3 bootstrap.py --provider auto --json` to inspect the detected specs, selected provider, readiness state, and remaining manual steps.
- `--apply` now distinguishes between `ready_to_rename=true` and partial setup. If manual steps remain, the command exits non-zero instead of claiming the machine is fully ready.
- Successful bootstrap writes local runtime defaults to `.vision-file-name.local.json`, so `image_processor.py` reuses the chosen API base URL and model by default on that machine.

### 3. Create & Activate a Virtual Environment Manually

```bash
python3 -m venv .venv
source .venv/bin/activate  # macOS/Linux
# .venv\Scripts\activate  # Windows
```

### 4. Install Dependencies

```bash
.venv/bin/pip install -r requirements.txt
```

### 5. Start Your Local Vision Server
- **LM Studio:** Start the local server from the Developer tab and keep a vision-capable model loaded. Default base URL: `http://127.0.0.1:1234/v1`
- **Ollama:** Start Ollama, pull a vision-capable model, and use its OpenAI-compatible endpoint. Default base URL: `http://127.0.0.1:11434/v1`

---

## Usage

Run the script from your terminal:

```bash
.venv/bin/python image_processor.py [OPTIONS] [-d <path_to_image_directory>]
```

### Common Examples

- **Interactive directory selection:**
  ```bash
  .venv/bin/python image_processor.py
  ```
- **Specify directory, dry run, verbose:**
  ```bash
  .venv/bin/python image_processor.py -d ~/Pictures/Products --dry-run -v
  ```
- **Use Ollama instead of LM Studio:**
  ```bash
  .venv/bin/python image_processor.py -d ./images -y --api-base-url http://127.0.0.1:11434/v1 --model <your-ollama-vision-model>
  ```
- **Inspect bootstrap readiness for the current machine:**
  ```bash
  python3 bootstrap.py --provider auto --json
  ```
- **Skip confirmation prompt:**
  ```bash
  .venv/bin/python image_processor.py -d ./images -y
  ```

### Key Options

- `-d`, `--target-directory DIR`  
  Directory to scan (prompts interactively if omitted).
- `--api-base-url URL`  
  API server base URL. LM Studio defaults to `http://127.0.0.1:1234/v1`; Ollama defaults to `http://127.0.0.1:11434/v1`.
- `--model MODEL_NAME`  
  Model identifier (default: `llama3.1-11b-vision-instruct`). Model names are provider-specific and may differ between LM Studio and Ollama.
- `--temperature FLOAT`  
  LLM temperature (default: 0.3).
- `--max-tokens INT`  
  Max tokens for LLM response (default: 50).
- `--prefix PREFIX`  
  Prefix for renamed files (default: `IMGSCAN`).
- `--naming-scheme {original_prefix_desc|prefix_desc|desc_only}`  
  File naming style.
- `--skip-processed/--no-skip-processed`  
  Skip files already processed (default: True).
- `--dry-run`  
  Preview changes without renaming files. The API is still called to generate filenames.
- `-y`, `--yes`  
  Skip confirmation prompt.
- `-v`, `--verbose`  
  Enable detailed logging.
- `-h`, `--help`  
  Show help and exit.

---

## Configuration & Customization

- **API Server:**
  - Must expose `POST /v1/chat/completions` (for example, LM Studio or Ollama).
  - Ensure the selected model supports vision/image input.
  - This script does not send an `Authorization` header; it is intended for local LM Studio/Ollama use.
- **Prompt Customization:**
  - The internal prompt is optimized for concise, underscored keywords.
  - For advanced use, modify the prompt in `image_processor.py`.
- **Naming Schemes:**
  - `original_prefix_desc`: `{orig}_{prefix}_{desc}.ext` (default)
  - `prefix_desc`: `{prefix}_{desc}.ext`
  - `desc_only`: `{desc}.ext` (cannot skip processed files reliably)

## Automation Notes

- Exit code `0`: all attempted files succeeded, or there were no processable image files.
- Exit code `1`: one or more files failed, or the CLI was interrupted by invalid input or a validation error.
- `bootstrap.py` exit code `0`: the repo and local runtime are ready for image renaming.
- `bootstrap.py` exit code `2`: bootstrap actions ran, but manual steps remain before the runtime is ready.

---

## Troubleshooting

- **API Errors:**
  - Ensure your API server is running and accessible.
  - Check model compatibility and logs for errors (404, 500, timeouts).
  - For Ollama, confirm you are using the `/v1` base URL and a vision-capable model name.
- **File Not Renamed:**
  - Check for invalid characters in generated keywords.
  - Use `--dry-run` and `-v` to debug.
- **Processed Files Repeated:**
  - Ensure prefix and naming scheme are set correctly.

---

## Contributing

Contributions are welcome! Please open issues or pull requests on [GitHub](https://github.com/rogu3bear/vision-file-name).

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

---

## Links

- **GitHub Repository:** [https://github.com/rogu3bear/vision-file-name](https://github.com/rogu3bear/vision-file-name)
- **LM Studio local server docs:** [https://lmstudio.ai/docs/developer/core/server](https://lmstudio.ai/docs/developer/core/server)
- **Ollama OpenAI compatibility docs:** [https://docs.ollama.com/api/openai-compatibility](https://docs.ollama.com/api/openai-compatibility)

---

## Acknowledgements

- Built with [requests](https://docs.python-requests.org/), [Pillow](https://python-pillow.org/), [tqdm](https://tqdm.github.io/), and [prompt_toolkit](https://python-prompt-toolkit.readthedocs.io/). 
