#!/usr/bin/env python3
"""Shared DeepSeek automation service used by CLI and API server."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
import time
from pathlib import Path
from typing import Optional

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

DEFAULT_LOGIN_URL = "https://chat.deepseek.com/sign_in"
DEFAULT_PROMPT_DIR = "promot"
DEFAULT_RESULT_DIR = "reuslta"
SEND_XPATH = "xpath=//*[@id='root']/div/div/div[2]/div[3]/div/div/div[2]/div[2]/div/div[3]/div[2]/div[3]/div[2]/div"


@dataclass
class DeepSeekRunConfig:
    email: str
    password: str
    url: str = DEFAULT_LOGIN_URL
    prompt_dir: str = DEFAULT_PROMPT_DIR
    result_dir: str = DEFAULT_RESULT_DIR
    result_file: Optional[str] = None
    headless: bool = False
    timeout_ms: int = 15000


def pick(value: Optional[str], env_name: str) -> Optional[str]:
    if value:
        return value
    return os.environ.get(env_name)


def fill_first(page, selectors: list[str], value: str, timeout_ms: int) -> bool:
    for selector in selectors:
        loc = page.locator(selector)
        if loc.count() > 0:
            loc.first.fill(value, timeout=timeout_ms)
            return True
    return False


def click_first(page, selectors: list[str], timeout_ms: int) -> bool:
    for selector in selectors:
        loc = page.locator(selector)
        if loc.count() > 0:
            loc.first.click(timeout=timeout_ms)
            return True
    return False


def collect_prompt_files(prompt_dir: str) -> list[Path]:
    path = Path(prompt_dir)
    if not path.exists() or not path.is_dir():
        raise FileNotFoundError(f"Prompt directory not found: {path}")

    files = sorted([p for p in path.iterdir() if p.is_file()])
    if not files:
        raise ValueError(f"No prompt files found in: {path}")
    return files


def collect_non_utf8_files(files: list[Path]) -> list[str]:
    skipped: list[str] = []
    for file_path in files:
        try:
            file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            skipped.append(file_path.name)
    return skipped


def get_candidate_response_blocks(page) -> list[str]:
    selectors = [
        "div.ds-markdown",
        "div.markdown",
        "[data-testid*='assistant']",
        "[class*='assistant']",
    ]
    for selector in selectors:
        loc = page.locator(selector)
        texts: list[str] = []
        for i in range(loc.count()):
            text = loc.nth(i).inner_text().strip()
            if text:
                texts.append(text)
        if texts:
            return texts
    return []


def click_send(page, timeout_ms: int) -> bool:
    return click_first(
        page,
        [
            SEND_XPATH,
            "button[aria-label*='send' i]",
            "button:has-text('Send')",
            "button:has-text('Submit')",
            "button[type='submit']",
        ],
        timeout_ms,
    )


def wait_for_login_complete(page, timeout_ms: int) -> Optional[str]:
    input_selectors = ["textarea", "[contenteditable='true']", "[role='textbox']"]
    deadline = time.time() + (timeout_ms / 1000)
    while time.time() < deadline:
        on_login_route = "sign_in" in page.url or "login" in page.url
        email_fields = page.locator("input[type='email'], input[name='email']").count()
        if not on_login_route and email_fields == 0:
            for selector in input_selectors:
                if page.locator(selector).count() > 0:
                    return selector
        time.sleep(0.5)
    return None


def send_uploaded_files(
    page,
    chat_selector: str,
    baseline_count: int,
    timeout_ms: int,
) -> bool:
    deadline = time.time() + (timeout_ms / 1000)
    while time.time() < deadline:
        if len(get_candidate_response_blocks(page)) > baseline_count:
            return True

        try:
            if click_send(page, 1200):
                time.sleep(0.8)
                if len(get_candidate_response_blocks(page)) > baseline_count:
                    return True
        except Exception:
            pass

        try:
            box = page.locator(chat_selector).first
            box.click(timeout=800)
            box.press("Enter", timeout=800)
            time.sleep(0.8)
            if len(get_candidate_response_blocks(page)) > baseline_count:
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def upload_files(page, files: list[Path], timeout_ms: int) -> bool:
    file_paths = [str(p.resolve()) for p in files]
    input_loc = page.locator("input[type='file']")
    if input_loc.count() > 0:
        try:
            input_loc.first.set_input_files(file_paths, timeout=timeout_ms)
            return True
        except Exception:
            pass

    attach_selectors = [
        "button[aria-label*='upload' i]",
        "button[aria-label*='attach' i]",
        "button:has-text('Upload')",
        "button:has-text('Attach')",
        "[role='button'][aria-label*='upload' i]",
        "[role='button'][aria-label*='attach' i]",
    ]
    for selector in attach_selectors:
        button = page.locator(selector)
        if button.count() == 0:
            continue
        try:
            with page.expect_file_chooser(timeout=timeout_ms) as fc_info:
                button.first.click(timeout=timeout_ms)
            fc_info.value.set_files(file_paths)
            return True
        except Exception:
            continue
    return False


def wait_for_response_text(page, baseline_count: int, timeout_ms: int) -> str:
    deadline = time.time() + (timeout_ms / 1000)
    last = ""
    stable_ticks = 0

    while time.time() < deadline:
        blocks = get_candidate_response_blocks(page)
        if len(blocks) > baseline_count:
            current = blocks[-1].strip()
            if current:
                if current == last:
                    stable_ticks += 1
                else:
                    stable_ticks = 0
                    last = current
                if stable_ticks >= 3:
                    return current
        time.sleep(1)
    raise TimeoutError("Timed out waiting for model response to finish.")


def send_prompt_text(page, chat_selector: str, prompt_text: str, timeout_ms: int) -> None:
    box = page.locator(chat_selector).first
    box.click(timeout=timeout_ms)
    box.fill(prompt_text, timeout=timeout_ms)

    try:
        if click_send(page, 1200):
            return
    except Exception:
        pass

    try:
        box.press("Enter", timeout=timeout_ms)
        return
    except Exception:
        pass

    # Fallback for UIs that require Ctrl/Cmd+Enter to submit.
    try:
        box.press("Control+Enter", timeout=timeout_ms)
        return
    except Exception:
        pass
    box.press("Meta+Enter", timeout=timeout_ms)


def fill_prompt_text(page, chat_selector: str, prompt_text: str, timeout_ms: int) -> None:
    box = page.locator(chat_selector).first
    box.click(timeout=timeout_ms)
    box.fill(prompt_text, timeout=timeout_ms)


def send_prompt_with_retries(
    page,
    chat_selector: str,
    baseline_count: int,
    timeout_ms: int,
) -> bool:
    deadline = time.time() + (timeout_ms / 1000)
    while time.time() < deadline:
        if len(get_candidate_response_blocks(page)) > baseline_count:
            return True

        try:
            if click_send(page, 1200):
                time.sleep(0.8)
                if len(get_candidate_response_blocks(page)) > baseline_count:
                    return True
        except Exception:
            pass

        for key in ("Enter", "Control+Enter", "Meta+Enter"):
            try:
                box = page.locator(chat_selector).first
                box.click(timeout=800)
                box.press(key, timeout=800)
                time.sleep(0.8)
                if len(get_candidate_response_blocks(page)) > baseline_count:
                    return True
            except Exception:
                pass
        time.sleep(1)
    return False


def save_result(
    result_dir: str,
    result_file: Optional[str],
    uploaded_files: list[Path],
    response: str,
) -> Path:
    out_dir = Path(result_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if result_file:
        out_path = out_dir / result_file
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = out_dir / f"deepseek_result_{stamp}.txt"

    content = (
        f"Generated at: {datetime.now().isoformat(timespec='seconds')}\n\n"
        f"Uploaded files:\n" + "\n".join(f"- {p.name}" for p in uploaded_files) + "\n\n"
        f"Response:\n{response}\n"
    )
    out_path.write_text(content, encoding="utf-8")
    return out_path


def login_and_open_chat(page, config: DeepSeekRunConfig) -> str:
    page.goto(config.url, wait_until="domcontentloaded", timeout=config.timeout_ms)

    email_ok = fill_first(
        page,
        [
            "input[type='email']",
            "input[name='email']",
            "input[autocomplete='email']",
            "input[placeholder*='mail' i]",
        ],
        config.email,
        config.timeout_ms,
    )

    password_ok = fill_first(
        page,
        [
            "input[type='password']",
            "input[name='password']",
            "input[autocomplete='current-password']",
            "input[placeholder*='password' i]",
        ],
        config.password,
        config.timeout_ms,
    )

    if not email_ok or not password_ok:
        raise RuntimeError(
            "Could not find one or more login fields automatically. "
            "Try changing selectors or run non-headless to inspect."
        )

    submitted = click_first(
        page,
        [
            "button[type='submit']",
            "button:has-text('Sign in')",
            "button:has-text('Log in')",
            "button:has-text('Continue')",
        ],
        config.timeout_ms,
    )

    if not submitted:
        raise RuntimeError("Filled credentials but did not find submit button automatically.")

    try:
        page.wait_for_url("**/chat**", timeout=7000)
    except PlaywrightTimeoutError:
        pass

    chat_selector = wait_for_login_complete(page, 180000)
    if not chat_selector:
        raise RuntimeError("Login did not complete to chat screen in time.")
    return chat_selector


class DeepSeekChatSession:
    """Keeps a browser session open for multi-turn terminal chat."""

    def __init__(self, config: DeepSeekRunConfig):
        self.config = config
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._chat_selector = None

    def open(self) -> None:
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=self.config.headless)
        self._context = self._browser.new_context()
        self._page = self._context.new_page()
        self._chat_selector = login_and_open_chat(self._page, self.config)

    def ask(self, prompt_text: str) -> str:
        if not self._page or not self._chat_selector:
            raise RuntimeError("Chat session is not open.")
        if not prompt_text.strip():
            raise ValueError("Prompt text cannot be empty.")

        baseline = len(get_candidate_response_blocks(self._page))
        send_prompt_text(self._page, self._chat_selector, prompt_text, self.config.timeout_ms)
        return wait_for_response_text(self._page, baseline, 180000)

    def close(self) -> None:
        if self._context:
            self._context.close()
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._chat_selector = None

    def __enter__(self) -> "DeepSeekChatSession":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def run_deepseek_job(config: DeepSeekRunConfig) -> dict:
    prompt_files = collect_prompt_files(config.prompt_dir)
    skipped_files = collect_non_utf8_files(prompt_files)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=config.headless)
        context = browser.new_context()
        page = context.new_page()

        try:
            chat_selector = login_and_open_chat(page, config)

            uploaded = upload_files(page, prompt_files, config.timeout_ms)
            if not uploaded:
                raise RuntimeError("Could not upload files automatically.")

            time.sleep(2)
            baseline = len(get_candidate_response_blocks(page))
            if not send_uploaded_files(page, chat_selector, baseline, 45000):
                raise RuntimeError("Could not send files after upload (button/Enter failed).")

            response = wait_for_response_text(page, baseline, 180000)
            out_path = save_result(config.result_dir, config.result_file, prompt_files, response)

            return {
                "output_path": str(out_path),
                "response": response,
                "uploaded_files": [p.name for p in prompt_files],
                "skipped_non_utf8_files": skipped_files,
            }
        finally:
            context.close()
            browser.close()


def run_deepseek_prompt(config: DeepSeekRunConfig, prompt_text: str) -> dict:
    with DeepSeekChatSession(config) as session:
        response = session.ask(prompt_text)
        return {"prompt": prompt_text, "response": response}


def run_deepseek_query_with_optional_files(
    config: DeepSeekRunConfig,
    query: str,
    files: Optional[list[Path]] = None,
) -> dict:
    if not query.strip():
        raise ValueError("Query text cannot be empty.")
    upload_files_list = files or []
    skipped_files = collect_non_utf8_files(upload_files_list) if upload_files_list else []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=config.headless)
        context = browser.new_context()
        page = context.new_page()

        try:
            chat_selector = login_and_open_chat(page, config)

            if upload_files_list:
                uploaded = upload_files(page, upload_files_list, config.timeout_ms)
                if not uploaded:
                    raise RuntimeError("Could not upload files automatically.")
                time.sleep(2)

            baseline = len(get_candidate_response_blocks(page))
            fill_prompt_text(page, chat_selector, query, config.timeout_ms)
            if not send_prompt_with_retries(page, chat_selector, baseline, 45000):
                raise RuntimeError("Could not send query after upload (button/Enter failed).")
            response = wait_for_response_text(page, baseline, 180000)

            out_path = save_result(config.result_dir, config.result_file, upload_files_list, response)
            return {
                "query": query,
                "response": response,
                "output_path": str(out_path),
                "uploaded_files": [p.name for p in upload_files_list],
                "skipped_non_utf8_files": skipped_files,
            }
        finally:
            context.close()
            browser.close()
