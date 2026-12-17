"""Dependency-free local web server for the LeadFlow AI demo."""

from __future__ import annotations

import argparse
import json
import traceback
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .ai_assessment import AIResponseError
from .deepseek_client import (
    DeepSeekConfig,
    DeepSeekConfigurationError,
    DeepSeekError,
    DeepSeekLeadAssessor,
)

AssessorFactory = Callable[[], DeepSeekLeadAssessor]

STATIC_DIR = Path(__file__).with_name("static")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
MAX_BODY_BYTES = 32 * 1024
MAX_INQUIRY_LENGTH = 4000


def create_deepseek_assessor() -> DeepSeekLeadAssessor:
    """Build a real DeepSeek assessor from local environment variables."""

    return DeepSeekLeadAssessor(DeepSeekConfig.from_env())


class LeadFlowServer(ThreadingHTTPServer):
    """HTTP server with an injectable assessor for tests and local demos."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        assessor_factory: AssessorFactory,
    ) -> None:
        self.assessor_factory = assessor_factory
        super().__init__(server_address, LeadFlowRequestHandler)


class LeadFlowRequestHandler(BaseHTTPRequestHandler):
    """Serve the static demo and two small JSON endpoints."""

    server: LeadFlowServer

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/health":
            config = DeepSeekConfig.from_env(required=False)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "configured": config.configured,
                    "model": config.model if config.configured else None,
                },
            )
            return

        static_entry = STATIC_FILES.get(path)
        if static_entry is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "页面不存在"})
            return

        filename, content_type = static_entry
        file_path = STATIC_DIR / filename
        if not file_path.exists():
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"ok": False, "error": "静态页面文件缺失"},
            )
            return

        body = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self._security_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path != "/api/assess":
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "接口不存在"})
            return

        try:
            body = self._read_json_body()
        except ValueError as error:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(error)})
            return

        inquiry = body.get("inquiry")
        if not isinstance(inquiry, str) or not inquiry.strip():
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": "请输入客户咨询内容"},
            )
            return
        if len(inquiry.strip()) > MAX_INQUIRY_LENGTH:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": f"客户咨询不能超过 {MAX_INQUIRY_LENGTH} 个字符"},
            )
            return

        try:
            assessor = self.server.assessor_factory()
            assessment = assessor.assess(inquiry)
        except DeepSeekConfigurationError as error:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"ok": False, "error": str(error), "code": "not_configured"},
            )
            return
        except AIResponseError as error:
            self._send_json(
                HTTPStatus.BAD_GATEWAY,
                {
                    "ok": False,
                    "error": f"模型输出未通过格式校验：{error}",
                    "code": "invalid_model_response",
                },
            )
            return
        except DeepSeekError as error:
            self._send_json(
                HTTPStatus.BAD_GATEWAY,
                {"ok": False, "error": str(error), "code": "model_request_failed"},
            )
            return
        except ValueError as error:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(error)})
            return
        except Exception:
            traceback.print_exc()
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"ok": False, "error": "服务内部错误，请查看终端日志"},
            )
            return

        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "assessment": assessment.to_dict(),
                "meta": {
                    "model_provider": "deepseek",
                    "decision_engine": "deterministic_rules",
                    "human_in_the_loop": assessment.human_review,
                },
            },
        )

    def _read_json_body(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or "0")
        except ValueError as error:
            raise ValueError("请求长度无效") from error
        if length <= 0:
            raise ValueError("请求内容不能为空")
        if length > MAX_BODY_BYTES:
            raise ValueError("请求内容过大")

        raw_body = self.rfile.read(length)
        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("请求内容不是合法 JSON") from error
        if not isinstance(parsed, dict):
            raise ValueError("请求 JSON 必须是对象")
        return parsed

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._security_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'")

    def log_message(self, format: str, *args: object) -> None:
        return


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    assessor_factory: AssessorFactory | None = None,
) -> LeadFlowServer:
    """Create the local web server without starting its event loop."""

    return LeadFlowServer(
        (host, port),
        assessor_factory or create_deepseek_assessor,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ai_automation.web",
        description="Run the LeadFlow AI local demo.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    server = create_server(args.host, args.port)
    config = DeepSeekConfig.from_env(required=False)
    print(f"LeadFlow AI 已启动：http://{args.host}:{args.port}")
    if not config.configured:
        print("提示：尚未配置 MODEL_API_KEY。填写项目根目录的 .env 后重新启动。")
    print("按 Ctrl+C 停止服务。")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
