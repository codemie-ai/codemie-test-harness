# Copyright 2026 EPAM Systems, Inc. (“EPAM”)
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Local stand-in for the deployed ``/code-assistant-api`` gateway used by the CLI agents.

The CodeMie CLI agents (``codemie-opencode``, ``codemie-pi``, ``codemie``) talk to
``<base>/code-assistant-api``. A local CodeMie backend has neither that path prefix nor the
LLM proxy routes, so a local run needs a small gateway in front of it:

* ``/code-assistant-api`` is stripped from the path;
* the LLM routes (``/v1/chat/completions``, ``/v1/responses``, ``/v1/messages`` ...) go to the
  local LiteLLM proxy with its master key, and the catalog deployment name in the body is mapped
  to the LiteLLM model name;
* every other route goes to the CodeMie backend unchanged.

Model limitation, not a product behaviour: ``gpt-5.1-codex`` accepts only
``text.verbosity = "medium"`` while OpenCode 2.2.7 sends ``"low"``. The gateway rewrites the
verbosity to ``"medium"`` for codex models so the request is accepted.

The gateway is started only when nothing answers on its port and stops only what it started.
"""

import http.client
import json
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from codemie_test_harness.tests.utils.cli_preview_utils import is_preview_stand
from codemie_test_harness.tests.utils.credentials_manager import CredentialsManager

GATEWAY_PATH_PREFIX = "/code-assistant-api"

# Setting that holds the master key of the local stand's LiteLLM proxy (no default in code).
LITELLM_KEY_SETTING = "CLI_LITELLM_KEY"

_LLM_ROUTE = re.compile(
    r"^/(v1/)?(chat/completions|completions|messages(/count_tokens)?|responses"
    r"|embeddings|models)(\?|$|/)"
)

# Catalog deployment name -> LiteLLM model name.
_MODEL_MAP = {
    "us.anthropic.claude-haiku-4-5-20251001-v1:0": "claude-haiku-4-5-20251001",
    "us.anthropic.claude-sonnet-4-5-20250929-v1:0": "claude-4-5-sonnet",
    "us.anthropic.claude-sonnet-4-6": "claude-sonnet-4-6",
    "us.anthropic.claude-opus-4-5-20251101-v1:0": "claude-opus-4-5-20251101",
    "us.anthropic.claude-opus-4-6-v1": "claude-opus-4-6-20260205",
    "gemini-3-flash-preview": "gemini-3.7-flash",
    "gemini-3.1-pro-preview": "gemini-3.1-pro",
}
_GPT_41_DATED = re.compile(r"^(gpt-4\.1(-mini)?)-2025-04-14$")
_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "transfer-encoding",
    "content-length",
    "proxy-connection",
    "upgrade",
    "te",
    "trailer",
}


def map_model_name(model: str) -> str:
    """LiteLLM model name for a CodeMie catalog deployment name."""
    if model in _MODEL_MAP:
        return _MODEL_MAP[model]
    if model.startswith("codemie-gpt-"):
        return _GPT_41_DATED.sub(r"\1", model[len("codemie-") :])
    return model


def is_port_answering(host: str, port: int, timeout: float = 1.0) -> bool:
    """True when something accepts TCP connections on ``host:port``."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class LocalGateway:
    """Threaded gateway on ``127.0.0.1:<port>``; see the module docstring."""

    def __init__(
        self,
        port: int = 8090,
        backend_port: int = 8080,
        litellm_port: int = 4000,
        litellm_key: Optional[str] = None,
    ):
        self.port = port
        self._backend = ("127.0.0.1", backend_port)
        self._litellm = ("127.0.0.1", litellm_port)
        self._litellm_key = litellm_key
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def base_url(self) -> str:
        return f"http://localhost:{self.port}"

    def start(self) -> None:
        self._litellm_key = self._litellm_key or CredentialsManager.get_parameter(
            LITELLM_KEY_SETTING, ""
        )
        if not self._litellm_key:
            raise RuntimeError(
                f"blocked: {LITELLM_KEY_SETTING} is not set (master key of the local stand's "
                "LiteLLM proxy, needed by the local gateway)"
            )
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            # HTTP/1.0 style: the body ends when the connection closes, which keeps
            # streamed (SSE) responses simple.
            protocol_version = "HTTP/1.0"

            def log_message(self, *args):
                return

            def _handle(self):
                gateway._forward(self)

            do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _handle

        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def _forward(self, handler: BaseHTTPRequestHandler) -> None:
        path = handler.path
        if path.startswith(GATEWAY_PATH_PREFIX):
            path = path[len(GATEWAY_PATH_PREFIX) :] or "/"
        to_llm = bool(_LLM_ROUTE.match(path))
        host, port = self._litellm if to_llm else self._backend

        length = int(handler.headers.get("Content-Length") or 0)
        body = handler.rfile.read(length) if length else b""
        headers = {
            k: v
            for k, v in handler.headers.items()
            if k.lower() not in _HOP_BY_HOP and k.lower() != "host"
        }
        headers["Host"] = f"localhost:{port}"
        if to_llm:
            for name in [
                k for k in headers if k.lower() in ("authorization", "x-api-key")
            ]:
                del headers[name]
            headers["Authorization"] = f"Bearer {self._litellm_key}"
            body = self._rewrite_llm_body(path, body, handler.headers)
        headers["Content-Length"] = str(len(body))

        try:
            conn = http.client.HTTPConnection(host, port, timeout=600)
            conn.request(handler.command, path, body=body, headers=headers)
            resp = conn.getresponse()
        except OSError as exc:
            handler.send_response(502)
            handler.end_headers()
            handler.wfile.write(str(exc).encode("utf-8", "replace"))
            return
        handler.send_response(resp.status)
        for key, value in resp.getheaders():
            if key.lower() not in _HOP_BY_HOP:
                handler.send_header(key, value)
        handler.end_headers()
        try:
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    break
                handler.wfile.write(chunk)
                handler.wfile.flush()
        except OSError:
            pass
        finally:
            conn.close()

    def _rewrite_llm_body(self, path: str, body: bytes, req_headers) -> bytes:
        if not body or "json" not in (req_headers.get("Content-Type") or ""):
            return body
        try:
            payload = json.loads(body.decode("utf-8"))
        except ValueError:
            return body
        if not isinstance(payload, dict) or not payload.get("model"):
            return body
        payload["model"] = map_model_name(payload["model"])
        text = payload.get("text")
        if (
            "codex" in payload["model"]
            and isinstance(text, dict)
            and text.get("verbosity")
        ):
            text["verbosity"] = "medium"
        return json.dumps(payload).encode("utf-8")


def llm_unreachable_reason(
    gateway_origin: str, model: str, timeout: float = 45.0
) -> Optional[str]:
    """Why the Responses API model cannot answer through the gateway, or None when it answers.

    One minimal ``POST /code-assistant-api/v1/responses``; the upstream model provider of the
    local LiteLLM is a separate network hop that can be down independently of the stand.
    On the preview stand (``CLI_STAND=preview``) there is no unauthenticated probe: the CLI run
    itself is the check, so nothing is reported here.
    """
    if is_preview_stand():
        return None
    host, _, port = gateway_origin.split("//", 1)[1].partition(":")
    body = json.dumps({"model": model, "input": "ping", "max_output_tokens": 16})
    connection = http.client.HTTPConnection(host, int(port), timeout=timeout)
    try:
        connection.request(
            "POST",
            f"{GATEWAY_PATH_PREFIX}/v1/responses",
            body,
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        payload = response.read().decode("utf-8", errors="replace")
    except (OSError, http.client.HTTPException) as error:
        return f"{type(error).__name__}: {error}"
    finally:
        connection.close()
    if response.status == 200:
        return None
    return f"HTTP {response.status}: {payload[:300]}"
