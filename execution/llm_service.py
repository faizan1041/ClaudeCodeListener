"""
LLM Service - Routes messages to Ollama (default) or Claude Code CLI.

Backend selection:
    LLM_BACKEND=ollama   -> use local Ollama (default)
    LLM_BACKEND=claude   -> use Claude Code CLI, fall back to Ollama on failure

The backend is re-read from the environment on every call so the control-centre
toggle (which writes LLM_BACKEND into .env and restarts the process) takes effect
immediately after restart.
"""
import subprocess
import json
import os
import httpx
from typing import Callable, Optional, Tuple

# Ollama configuration
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen:latest")


def _current_backend() -> str:
    """Return the active backend: 'claude' or 'ollama'. Defaults to ollama."""
    value = (os.getenv("LLM_BACKEND") or "ollama").strip().lower()
    return "claude" if value == "claude" else "ollama"


def get_llm_response(message: str, system_prompt: str = None, working_dir: str = None,
                     log_callback: Optional[Callable[[str], None]] = None,
                     resume_session: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """
    Get a response from the active LLM backend.

    Defaults to Ollama. If LLM_BACKEND=claude, routes through Claude Code CLI
    and only falls back to Ollama if the Claude call fails.
    """
    # Build the prompt
    prompt = message
    if system_prompt:
        prompt = f"{system_prompt}\n\nUser message: {message}"

    backend = _current_backend()
    if log_callback:
        log_callback(f"[llm_service] backend={backend}")

    if backend == "ollama":
        return _get_ollama_response(prompt, log_callback)

    # backend == "claude" -> try Claude Code, fall back to Ollama on failure
    return _get_claude_code_response(
        prompt=prompt,
        working_dir=working_dir,
        log_callback=log_callback,
        resume_session=resume_session,
    )


def _get_claude_code_response(prompt: str, working_dir: Optional[str],
                              log_callback: Optional[Callable[[str], None]],
                              resume_session: Optional[str]) -> Tuple[str, Optional[str]]:
    """Invoke Claude Code CLI. Falls back to Ollama on any failure."""
    # Set working directory (use env var or fallback to current dir)
    cwd = working_dir or os.getenv("CLAUDE_WORKSPACE") or os.getcwd()

    # Build environment with OAuth token
    env = os.environ.copy()
    # Ensure /usr/local/bin is in PATH for finding claude CLI
    current_path = env.get("PATH", "")
    if "/usr/local/bin" not in current_path:
        env["PATH"] = f"/usr/local/bin:{current_path}"
    oauth_token = os.getenv("CLAUDE_CODE_OAUTH_TOKEN")
    if oauth_token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = oauth_token

    # Resolve the claude CLI: prefer CLAUDE_CLI_PATH, then shutil.which on the
    # listener's PATH, then common install locations. Hardcoding /usr/local/bin
    # breaks on nvm-based installs where claude lives under ~/.nvm/.
    import shutil
    claude_bin = (
        os.getenv("CLAUDE_CLI_PATH")
        or shutil.which("claude", path=env.get("PATH"))
        or shutil.which("claude")
    )
    if not claude_bin:
        for candidate in ("/usr/local/bin/claude",
                          os.path.expanduser("~/.nvm/versions/node/v20.19.3/bin/claude")):
            if os.path.exists(candidate):
                claude_bin = candidate
                break
    if not claude_bin:
        err = "claude CLI not found on PATH; set CLAUDE_CLI_PATH"
        if log_callback:
            log_callback(f"[llm_service] {err}, falling back to Ollama...")
        print(f"[llm_service] {err}, falling back to Ollama...")
        return _get_ollama_response(prompt, log_callback)
    cmd = [claude_bin, "-p", prompt, "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions"]

    # Add resume flag if continuing a session
    if resume_session:
        cmd.extend(["--resume", resume_session])

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=cwd,
            env=env
        )

        final_result = None
        session_id = None
        logs = []

        # Read streaming output line by line
        for line in process.stdout:
            line = line.strip()
            if not line:
                continue

            try:
                data = json.loads(line)
                event_type = data.get("type", "")

                # Capture different event types for logging
                if event_type == "assistant":
                    # Assistant message with content
                    message_data = data.get("message", {})
                    content = message_data.get("content", [])
                    for block in content:
                        if block.get("type") == "tool_use":
                            tool_name = block.get("name", "unknown")
                            log_entry = f"🔧 Using tool: {tool_name}"
                            logs.append(log_entry)
                            if log_callback:
                                log_callback(log_entry)
                        elif block.get("type") == "text":
                            text = block.get("text", "")[:200]
                            if text:
                                log_entry = f"💬 {text}"
                                logs.append(log_entry)
                                if log_callback:
                                    log_callback(log_entry)

                elif event_type == "result":
                    # Final result - capture session_id for continuation
                    final_result = data.get("result", "")
                    session_id = data.get("session_id")

            except json.JSONDecodeError:
                # Non-JSON line, just log it
                if line and log_callback:
                    log_callback(line)
                logs.append(line)

        process.wait(timeout=120)

        if process.returncode != 0:
            stderr = process.stderr.read()
            error_msg = stderr.strip() if stderr else f"Exit code {process.returncode}"
            print(f"[llm_service] Claude Code failed: {error_msg}, falling back to Ollama...")
            return _get_ollama_response(prompt, log_callback)

        if not final_result or final_result.strip() == "":
            print("[llm_service] Claude Code returned empty, falling back to Ollama...")
            return _get_ollama_response(prompt, log_callback)

        return final_result, session_id

    except subprocess.TimeoutExpired:
        process.kill()
        print("[llm_service] Claude Code timed out, falling back to Ollama...")
        return _get_ollama_response(prompt, log_callback)
    except FileNotFoundError:
        print("[llm_service] Claude Code CLI not found, falling back to Ollama...")
        return _get_ollama_response(prompt, log_callback)
    except Exception as e:
        print(f"[llm_service] Claude Code error: {e}, falling back to Ollama...")
        return _get_ollama_response(prompt, log_callback)


def _get_ollama_response(prompt: str, log_callback: Optional[Callable[[str], None]] = None) -> Tuple[str, Optional[str]]:
    """
    Fallback to Ollama when Claude Code is unavailable.

    Args:
        prompt: The full prompt to send
        log_callback: Optional callback for logging

    Returns:
        Tuple of (response_text, None) - no session_id for Ollama
    """
    if log_callback:
        log_callback(f"[ollama] Using fallback model: {OLLAMA_MODEL}")

    try:
        with httpx.Client(timeout=120.0) as client:
            response = client.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.7,
                        "num_predict": 2048,
                    }
                }
            )

            if response.status_code == 200:
                data = response.json()
                result = data.get("response", "")
                if log_callback:
                    log_callback(f"[ollama] Response generated ({len(result)} chars)")
                return result, None
            else:
                error_msg = f"Ollama API error {response.status_code}: {response.text}"
                print(f"[llm_service] {error_msg}")
                return f"Error: {error_msg}", None

    except httpx.ConnectError:
        error_msg = f"Cannot connect to Ollama at {OLLAMA_URL}. Is it running?"
        print(f"[llm_service] {error_msg}")
        return f"Error: {error_msg}", None
    except httpx.TimeoutException:
        error_msg = "Ollama request timed out"
        print(f"[llm_service] {error_msg}")
        return f"Error: {error_msg}", None
    except Exception as e:
        error_msg = f"Ollama error: {str(e)}"
        print(f"[llm_service] {error_msg}")
        return f"Error: {error_msg}", None


def get_llm_response_streaming(message: str, system_prompt: str = None, working_dir: str = None):
    """
    Get a streaming response from Claude Code CLI.
    Yields chunks of text as they arrive.
    """
    prompt = message
    if system_prompt:
        prompt = f"{system_prompt}\n\nUser message: {message}"

    cwd = working_dir or os.getenv("CLAUDE_WORKSPACE") or os.getcwd()

    env = os.environ.copy()
    oauth_token = os.getenv("CLAUDE_CODE_OAUTH_TOKEN")
    if oauth_token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = oauth_token

    try:
        claude_bin = "/usr/local/bin/claude"
        process = subprocess.Popen(
            [claude_bin, "-p", prompt, "--dangerously-skip-permissions"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=cwd,
            env=env
        )

        for line in process.stdout:
            yield line

        process.wait()

        if process.returncode != 0:
            error = process.stderr.read()
            yield f"\nError: {error}"

    except FileNotFoundError:
        yield "Error: Claude Code CLI not found"
    except Exception as e:
        yield f"Error: {str(e)}"


if __name__ == "__main__":
    response, session = get_llm_response("What is 2 + 2? Reply with just the number.")
    print(f"Response: {response}")
    print(f"Session: {session}")
