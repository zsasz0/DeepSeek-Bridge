#!/usr/bin/env python3
"""Interactive terminal chatbot + optional file-upload CLI flow."""

from __future__ import annotations

import argparse
from getpass import getpass
import json
import os
import shlex
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from deepseek_service import (
    DEFAULT_LOGIN_URL,
    DEFAULT_PROMPT_DIR,
    DEFAULT_RESULT_DIR,
    DeepSeekChatSession,
    DeepSeekRunConfig,
    run_deepseek_job,
)

RESET = "\033[0m"
BOLD = "\033[1m"
CYAN = "\033[96m"
BLUE = "\033[94m"
WHITE = "\033[97m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="DeepSeek terminal interface and automation CLI.")
    parser.add_argument("--mode", choices=["chat", "files"], default="chat")
    parser.add_argument("--email", help="DeepSeek account email (or use DEEPSEEK_EMAIL)")
    parser.add_argument("--password", help="DeepSeek account password (or use DEEPSEEK_PASSWORD)")
    parser.add_argument("--url", default=DEFAULT_LOGIN_URL, help="Login URL")
    parser.add_argument(
        "--prompt-dir",
        default=DEFAULT_PROMPT_DIR,
        help=f"Directory containing prompt files for files mode (default: {DEFAULT_PROMPT_DIR})",
    )
    parser.add_argument(
        "--result-dir",
        default=DEFAULT_RESULT_DIR,
        help=f"Directory for saved response in files mode (default: {DEFAULT_RESULT_DIR})",
    )
    parser.add_argument("--result-file", help="Optional exact output filename (inside --result-dir)")
    parser.add_argument(
        "--headless",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Set browser hidden/shown. If not set, defaults to hidden.",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=15000,
        help="Element wait timeout in milliseconds (default: 15000)",
    )
    return parser.parse_args()


def api_status_line() -> str:
    try:
        with urlopen("http://127.0.0.1:8010/health", timeout=1.5) as res:
            body = json.loads(res.read().decode("utf-8"))
            if body.get("status") == "ok":
                return "RUNNING"
    except (URLError, TimeoutError, ValueError, json.JSONDecodeError):
        pass
    return "NOT RUNNING"


def colorize(text: str, color: str) -> str:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return text
    return f"{color}{text}{RESET}"


def print_banner() -> None:
    title = [
        ".__  .__             .__    .___.___              ",
        "|  | |__| ________ __|__| __| _/|   | ____  ____  ",
        "|  | |  |/ ____/  |  \\  |/ __ | |   |/ ___\\/ __ \\ ",
        "|  |_|  < <_|  |  |  /  / /_/ | |   \\  \\__\\  ___/ ",
        "|____/__|\\__   |____/|__\\____ | |___|\\___  >___  >",
        "            |__|             \\/          \\/    \\/ ",
    ]
    for line in title:
        print(colorize(line, CYAN))
    print(colorize("LiquidIce Custom Chatbot Automation of DeepSeek v1\nCreate Your custom API", BOLD + WHITE))
    print("")


def print_top_status() -> None:
    print_banner()
    status = api_status_line()
    status_color = GREEN if status == "RUNNING" else RED
    print(colorize("=== DeepSeek Terminal Chat ===", BOLD + BLUE))
    print(f"API status: {colorize(status, status_color)} (http://127.0.0.1:8010)")
    print(colorize("Start API: python api_server.py", YELLOW))
    print(colorize("API docs: GET /docs", YELLOW))
    print(colorize("API quick use: POST /run-upload with form-data query (+optional files)", YELLOW))
    print("")


def print_api_docs_and_examples(email: str, password: str) -> None:
    print(colorize("=== API Documentation (Copy Ready) ===", BOLD + BLUE))
    print("Base URL: http://127.0.0.1:8010")
    print("1. GET /health -> server health")
    print("2. GET /docs -> full endpoint + parameter documentation")
    print("3. POST /run-upload (multipart) -> unified API")
    print("   Params: email, password, query(required), files(optional), headless, timeout_ms, result_dir, result_file, url")
    print("")
    print("Copy query command:")
    print(
        "curl -X POST http://127.0.0.1:8010/run-upload "
        f"-F {shlex.quote(f'email={email}')} "
        f"-F {shlex.quote(f'password={password}')} "
        "-F headless=true "
        "-F query='hi what s ur name'"
    )
    print("")
    print("Copy query + files command:")
    print(
        "curl -X POST http://127.0.0.1:8010/run-upload "
        f"-F {shlex.quote(f'email={email}')} "
        f"-F {shlex.quote(f'password={password}')} "
        "-F headless=true "
        "-F query='summarize attached files' "
        "-F files=@/path/to/file1.txt "
        "-F files=@/path/to/file2.png"
    )
    print("")


def resolve_headless(headless_flag: bool | None) -> bool:
    if headless_flag is not None:
        return headless_flag
    return True


def resolve_credentials(email_arg: str | None, password_arg: str | None) -> tuple[str, str]:
    _ = (email_arg, password_arg)
    email = input("DeepSeek email: ").strip()
    password = getpass("DeepSeek password: ").strip()
    if not email or not password:
        raise ValueError("Email and password are required.")
    return email, password


def run_chat_mode(config: DeepSeekRunConfig) -> int:
    print("Starting chat session. Type '/new' for a new chat, or 'exit'/'quit' to stop.")
    try:
        session = DeepSeekChatSession(config)
        session.open()
        try:
            while True:
                prompt = input("\nYou: ").strip()
                if prompt.lower() in {"exit", "quit"}:
                    print("Session closed.")
                    return 0
                if prompt.lower() == "/new":
                    print("Starting a new chat session...")
                    session.close()
                    session = DeepSeekChatSession(config)
                    session.open()
                    continue
                if not prompt:
                    continue
                try:
                    response = session.ask(prompt)
                except (RuntimeError, TimeoutError, ValueError) as exc:
                    print(f"Error: {exc}", file=sys.stderr)
                    continue
                print(f"\nAssistant:\n{response}")
        finally:
            session.close()
    except (RuntimeError, TimeoutError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


def run_files_mode(config: DeepSeekRunConfig) -> int:
    try:
        result = run_deepseek_job(config)
    except (FileNotFoundError, ValueError, RuntimeError, TimeoutError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if result["skipped_non_utf8_files"]:
        print(
            "Some files are non-UTF8 text (were still uploaded): "
            + ", ".join(result["skipped_non_utf8_files"]),
            file=sys.stderr,
        )
    print(f"Uploaded {len(result['uploaded_files'])} file(s) from {config.prompt_dir}.")
    print(f"Saved result to: {result['output_path']}")
    return 0


def start_server_if_needed(server_process: subprocess.Popen | None) -> subprocess.Popen | None:
    if api_status_line() == "RUNNING":
        print("API server is already running.")
        return server_process
    try:
        server_process = subprocess.Popen(
            [sys.executable, "api_server.py"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(1.2)
        print(f"Server status: {api_status_line()} (http://127.0.0.1:8010)")
        return server_process
    except Exception as exc:
        print(f"Failed to start server: {exc}", file=sys.stderr)
        return server_process


def stop_server_if_started(server_process: subprocess.Popen | None) -> subprocess.Popen | None:
    if not server_process or server_process.poll() is not None:
        print("No server process started by this app.")
        return None
    try:
        server_process.terminate()
        server_process.wait(timeout=5)
    except Exception:
        try:
            server_process.kill()
        except Exception:
            pass
    print("Server stopped.")
    return None


def print_menu(headless: bool) -> None:
    mode = "hidden" if headless else "shown"
    status = api_status_line()
    print(colorize("\n=== Main Menu ===", BOLD + BLUE))
    print(f"Browser mode: {mode}")
    print(f"API status: {status}")
    print("1) Start server")
    print("2) Stop server")
    print("3) Hide/Show browser")
    print("4) Show API usage")
    print("5) Open chat")
    print("0) Exit")


def run_main_menu(args: argparse.Namespace, email: str, password: str, headless: bool) -> int:
    server_process: subprocess.Popen | None = None
    while True:
        print_menu(headless)
        choice = input("Choose option: ").strip()

        if choice == "1":
            server_process = start_server_if_needed(server_process)
            continue
        if choice == "2":
            server_process = stop_server_if_started(server_process)
            continue
        if choice == "3":
            headless = not headless
            print(f"Browser mode is now: {'hidden' if headless else 'shown'}")
            continue
        if choice == "4":
            print_api_docs_and_examples(email, password)
            continue
        if choice == "5":
            config = DeepSeekRunConfig(
                email=email,
                password=password,
                url=args.url,
                prompt_dir=args.prompt_dir,
                result_dir=args.result_dir,
                result_file=args.result_file,
                headless=headless,
                timeout_ms=args.timeout_ms,
            )
            run_chat_mode(config)
            continue
        if choice == "0":
            stop_server_if_started(server_process)
            return 0
        print("Invalid option. Choose one of: 1,2,3,4,5,0")


def main() -> int:
    args = parse_args()
    print_top_status()

    try:
        email, password = resolve_credentials(args.email, args.password)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    headless = resolve_headless(args.headless)
    print(f"Browser mode: {'hidden' if headless else 'shown'}")
    return run_main_menu(args, email, password, headless)


if __name__ == "__main__":
    raise SystemExit(main())
