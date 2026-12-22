"""Small client for the local OCR service installed by Mokuro Browser."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


MAX_IMAGE_BYTES = 32 * 1024 * 1024


class MokuroOcrError(RuntimeError):
    pass


class MokuroOcrClient:
    """Reuse Mokuro Browser's service, or start its installed OCR backend on demand."""

    def __init__(self, config_dir):
        self.config_dir = Path(config_dir)
        self.token_path = self.config_dir / "mokuro-ocr-token"
        self._lock = threading.Lock()
        self._base_url = None
        self._token = None
        self._process = None
        self._log = None
        self._owns_server = False

    @staticmethod
    def _default_pairing_token_path():
        override = os.environ.get("MOKURO_BROWSER_HOME")
        if override:
            return Path(override) / "config" / "pairing-token"
        config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        return config_home / "mokuro-browser" / "pairing-token"

    @staticmethod
    def _server_command():
        candidates = [shutil.which("mokuro-browser"), str(Path.home() / ".local/bin/mokuro-browser")]
        data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
        install_record = data_home / "mokuro-browser-installer" / "install.json"
        try:
            environment = json.loads(install_record.read_text(encoding="utf-8")).get("environment")
            if environment:
                candidates.append(str(Path(environment) / "bin/mokuro-browser"))
        except (OSError, ValueError, TypeError):
            pass
        for candidate in candidates:
            if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
                return candidate
        return None

    def _request(self, method, path, token, port, data=None, content_type=None, timeout=3):
        request = Request(f"http://127.0.0.1:{port}{path}", data=data, method=method)
        request.add_header("Authorization", f"Bearer {token}")
        if content_type:
            request.add_header("Content-Type", content_type)
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            try:
                details = json.loads(error.read().decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                details = {}
            raise MokuroOcrError(details.get("error", f"Mokuro OCR returned HTTP {error.code}.")) from error
        except (URLError, TimeoutError, OSError) as error:
            raise MokuroOcrError(f"Could not connect to Mokuro OCR: {error}") from error

    def _use_existing_server(self):
        token_path = self._default_pairing_token_path()
        try:
            token = token_path.read_text(encoding="utf-8").strip()
        except OSError:
            return False
        if len(token) < 32:
            return False
        try:
            self._request("GET", "/health", token, 8766)
        except MokuroOcrError:
            return False
        self._base_url, self._token = 8766, token
        return True

    def _create_token(self):
        self.config_dir.mkdir(parents=True, exist_ok=True)
        try:
            token = self.token_path.read_text(encoding="utf-8").strip()
        except OSError:
            token = ""
        if len(token) < 32:
            token = secrets.token_urlsafe(48)
            descriptor = os.open(self.token_path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(token)
        try:
            os.chmod(self.token_path, 0o600)
        except OSError:
            pass
        return token

    @staticmethod
    def _free_port():
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            return listener.getsockname()[1]

    def _start_server(self):
        command = self._server_command()
        if not command:
            raise MokuroOcrError(
                "Mokuro Browser's OCR runtime was not found. Install Mokuro Browser from its AppImage first."
            )
        self._token = self._create_token()
        self._base_url = self._free_port()
        self._log = (self.config_dir / "mokuro-ocr-server.log").open("a", encoding="utf-8")
        try:
            self._process = subprocess.Popen(
                [command, "serve", "--port", str(self._base_url), "--token-file", str(self.token_path)],
                stdin=subprocess.DEVNULL, stdout=self._log, stderr=subprocess.STDOUT,
                close_fds=True, start_new_session=True,
            )
        except OSError as error:
            self._log.close()
            self._log = None
            raise MokuroOcrError(f"Could not start Mokuro Browser's OCR service: {error}") from error

        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise MokuroOcrError(self._server_start_error())
            try:
                self._request("GET", "/health", self._token, self._base_url, timeout=1)
                self._owns_server = True
                return
            except MokuroOcrError:
                time.sleep(0.2)
        raise MokuroOcrError("Mokuro Browser's OCR service did not start in time.")

    def _server_start_error(self):
        detail = ""
        try:
            self._log.flush()
            lines = (self.config_dir / "mokuro-ocr-server.log").read_text(encoding="utf-8").splitlines()
            detail = " ".join(lines[-3:])
        except OSError:
            pass
        return "Mokuro Browser's OCR service stopped while starting." + (f" {detail}" if detail else "")

    def _ensure_server(self):
        with self._lock:
            if self._base_url and self._token:
                if not self._process or self._process.poll() is None:
                    return
                self._base_url = self._token = None
                self._owns_server = False
            if self._use_existing_server():
                return
            self._start_server()

    @staticmethod
    def _result_text(result):
        lines = []
        for block in result.get("blocks", []):
            block_lines = block.get("lines", [])
            text = " ".join(str(line).strip() for line in block_lines if str(line).strip())
            if text:
                lines.append(text)
        # A text input cannot display line breaks consistently across Qt styles.
        return " ".join(" ".join(lines).split())

    def recognize(self, image_bytes, status=None):
        if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
            raise MokuroOcrError("Image must be between 1 byte and 32 MB.")
        self._ensure_server()
        if status:
            status("Recognizing image with Mokuro OCR…")
        job = self._request("POST", "/jobs", self._token, self._base_url,
                            data=image_bytes, content_type="application/octet-stream", timeout=35)
        job_id = job.get("id")
        if not job_id:
            raise MokuroOcrError("Mokuro OCR did not return a scan job.")
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            if self._owns_server and self._process and self._process.poll() is not None:
                raise MokuroOcrError("Mokuro Browser's OCR service stopped during recognition.")
            time.sleep(0.35)
            job = self._request("GET", f"/jobs/{job_id}", self._token, self._base_url, timeout=8)
            if job.get("status") == "complete":
                return self._result_text(job.get("result") or {})
            if job.get("status") == "error":
                raise MokuroOcrError(job.get("error") or "Mokuro OCR could not read this image.")
        raise MokuroOcrError("Mokuro OCR took too long to finish.")

    def shutdown(self):
        if not self._owns_server or not self._base_url or not self._token:
            return
        try:
            self._request("POST", "/shutdown", self._token, self._base_url,
                          data=b"{}", content_type="application/json", timeout=2)
        except MokuroOcrError:
            pass
        if self._process:
            try:
                self._process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self._process.terminate()
                try:
                    self._process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._process.kill()
        if self._log:
            self._log.close()
            self._log = None
        self._owns_server = False
