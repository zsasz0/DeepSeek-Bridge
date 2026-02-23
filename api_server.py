#!/usr/bin/env python3
"""Flask API server for DeepSeek automation."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile

from flask import Flask, jsonify, request
from werkzeug.utils import secure_filename

from deepseek_service import (
    DEFAULT_LOGIN_URL,
    DEFAULT_RESULT_DIR,
    DeepSeekRunConfig,
    pick,
    run_deepseek_query_with_optional_files,
)

app = Flask(__name__)
API_DOCS = {
    "app": "LiquidIce DeepSeek Flask API",
    "base_url": "http://127.0.0.1:8010",
    "endpoints": [
        {
            "path": "/",
            "method": "GET",
            "description": "API identity and endpoint list.",
            "params": {},
        },
        {
            "path": "/health",
            "method": "GET",
            "description": "Health check.",
            "params": {},
        },
        {
            "path": "/docs",
            "method": "GET",
            "description": "Full API documentation with parameter details.",
            "params": {},
        },
        {
            "path": "/run-upload",
            "method": "POST multipart/form-data",
            "description": "Single unified API: send required query and optional files.",
            "params": {
                "email": "string form field, optional if env var is set",
                "password": "string form field, optional if env var is set",
                "query": "string form field, required",
                "files": "file field, optional; repeat for multiple files",
                "headless": "bool-like text, optional, default true",
                "timeout_ms": "int text 1000..300000, optional, default 15000",
                "result_dir": "string, optional, default reuslta",
                "result_file": "string, optional",
                "url": "string, optional, default DeepSeek login URL",
            },
        },
    ],
}


def _bool_from_text(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError("headless must be true/false.")


def _int_from_text(value: str | None, default: int, key: str) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"{key} must be an integer.") from exc


def _error(message: str, code: int):
    return jsonify({"ok": False, "error": message}), code


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.get("/")
def root():
    return jsonify(
        {
            "app": "LiquidIce DeepSeek Flask API",
            "ok": True,
            "endpoints": ["/health", "/docs", "/run-upload"],
        }
    )


@app.get("/docs")
def docs():
    return jsonify({"ok": True, "docs": API_DOCS})


@app.post("/run-upload")
def run_job_upload():
    email = pick(request.form.get("email"), "DEEPSEEK_EMAIL")
    password = pick(request.form.get("password"), "DEEPSEEK_PASSWORD")
    if not email or not password:
        return _error(
            "Missing credentials. Provide email/password or set DEEPSEEK_EMAIL/DEEPSEEK_PASSWORD.",
            400,
        )

    try:
        timeout_ms = _int_from_text(request.form.get("timeout_ms"), 15000, "timeout_ms")
        if timeout_ms < 1000 or timeout_ms > 300000:
            raise ValueError("timeout_ms must be between 1000 and 300000.")
        query = (request.form.get("query") or "").strip()
        if not query:
            return _error("query is required.", 400)

        headless = _bool_from_text(request.form.get("headless"), True)
        url = request.form.get("url", DEFAULT_LOGIN_URL)
        result_dir = request.form.get("result_dir", DEFAULT_RESULT_DIR)
        result_file = request.form.get("result_file") or None
        config = DeepSeekRunConfig(
            email=email,
            password=password,
            url=url,
            result_dir=result_dir,
            result_file=result_file,
            headless=headless,
            timeout_ms=timeout_ms,
        )

        uploaded_files = request.files.getlist("files")
        if not uploaded_files:
            result = run_deepseek_query_with_optional_files(config, query, files=[])
            return jsonify({"ok": True, "result": result})

        with tempfile.TemporaryDirectory(prefix="liquidice_upload_") as tmp_dir:
            temp_prompt_dir = Path(tmp_dir)
            saved_count = 0
            for file_storage in uploaded_files:
                if not file_storage or not file_storage.filename:
                    continue
                safe_name = secure_filename(file_storage.filename) or f"file_{saved_count + 1}"
                dest = temp_prompt_dir / safe_name
                file_storage.save(dest)
                saved_count += 1

            if saved_count == 0:
                return _error("No valid files were uploaded.", 400)

            saved_files = sorted(p for p in temp_prompt_dir.iterdir() if p.is_file())
            result = run_deepseek_query_with_optional_files(config, query, files=saved_files)
            return jsonify({"ok": True, "result": result})
    except (FileNotFoundError, ValueError, RuntimeError, TimeoutError) as exc:
        return _error(str(exc), 400)
    except Exception as exc:
        return _error(f"Internal error: {exc}", 500)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8010"))
    app.run(host="0.0.0.0", port=port)
