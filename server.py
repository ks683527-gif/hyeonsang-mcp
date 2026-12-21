"""현상분석 MCP 서버 (외부 MCP 라이브러리 없이 표준 라이브러리만 사용).

실행:
  python server.py                 # stdio (Claude Desktop/Code, ChatGPT 데스크톱·Codex, Gemini CLI)
  python server.py --http 8848     # Streamable HTTP  http://127.0.0.1:8848/mcp  (원격 연결·터널용)
"""
import contextlib
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hyeonsang import __version__  # noqa: E402
from hyeonsang import tools  # noqa: E402

PROTOCOLS = ["2025-06-18", "2025-03-26", "2024-11-05"]
INSTRUCTIONS = ("프로젝트 서울(project.seoul.go.kr) 설계공모 당선작 분석 도구. 사용자가 공모 URL을 주면 get_analysis_guide 로 순서와 스키마를 확인한 뒤 "
                "collect_competition → download_files(반복) → read_guideline → view_guideline_pages/save_site_image → view_work_images → build_report 순으로 진행한다. "
                "개요는 지침서·공모 페이지에 적힌 사실만 쓰고, 채점은 심사평 근거로 하며 공식 점수가 아님을 밝힌다.")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def handle(msg):
    """JSON-RPC 요청 1개 처리. 알림이면 None."""
    mid = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}
    if mid is None:  # notification
        return None

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}

    if method == "initialize":
        want = params.get("protocolVersion")
        return ok({"protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0],
                   "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}},
                   "serverInfo": {"name": "hyeonsang", "title": "현상분석", "version": __version__},
                   "instructions": INSTRUCTIONS})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": [{k: v for k, v in t.items() if k != "fn"} for t in tools.TOOLS]})
    if method == "tools/call":
        name = params.get("name")
        t = next((t for t in tools.TOOLS if t["name"] == name), None)
        if not t:
            return err(-32602, f"알 수 없는 도구: {name}")
        try:
            # 도구 내부 print 가 프로토콜(stdout)을 오염시키지 않도록 stderr 로 돌린다
            with contextlib.redirect_stdout(sys.stderr):
                content = t["fn"](params.get("arguments") or {})
            return ok({"content": content, "isError": False})
        except Exception as e:
            log(traceback.format_exc())
            return ok({"content": [{"type": "text", "text": f"오류: {e}"}], "isError": True})
    if method == "prompts/list":
        return ok({"prompts": tools.PROMPTS})
    if method == "prompts/get":
        p = next((p for p in tools.PROMPTS if p["name"] == params.get("name")), None)
        if not p:
            return err(-32602, "알 수 없는 프롬프트")
        return ok({"description": p["description"], "messages": tools.prompt_messages(p["name"], params.get("arguments"))})
    if method in ("resources/list",):
        return ok({"resources": []})
    if method in ("resources/templates/list",):
        return ok({"resourceTemplates": []})
    return err(-32601, f"지원하지 않는 메서드: {method}")


def handle_any(payload):
    if isinstance(payload, list):
        res = [r for r in (handle(m) for m in payload) if r is not None]
        return res or None
    return handle(payload)


def serve_stdio():
    out = sys.stdout.buffer
    log(f"hyeonsang MCP {__version__} (stdio) ready · 결과 폴더 기본값: {tools.DEFAULT_OUT}")
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            resp = handle_any(payload)
        if resp is not None:
            out.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()


def serve_http(port, host="127.0.0.1", token=None):
    """Streamable HTTP. 기본은 내 컴퓨터(127.0.0.1)에서만 접속.
    외부 공개(--public)는 토큰(HYEONSANG_TOKEN)이 있어야만 시작하며, 모든 /mcp 요청에 Bearer 토큰을 요구한다.
    브라우저 교차 출처(CORS) 요청은 허용하지 않는다(MCP 클라이언트는 브라우저가 아니므로 필요 없음)."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import hmac

    local_hosts = {"127.0.0.1", "localhost", "[::1]"}

    class H(BaseHTTPRequestHandler):
        def _send(self, code, body=b"", ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _allowed(self):
            """Host 검사(DNS 리바인딩 방지) + 토큰 검사."""
            if token is None:  # 로컬 전용 모드
                if self.headers.get("Host", "").rsplit(":", 1)[0] not in local_hosts:
                    self._send(403, b'{"error":"forbidden host"}')
                    return False
                return True
            sent = self.headers.get("Authorization", "")
            if not hmac.compare_digest(sent.encode(), f"Bearer {token}".encode()):
                self._send(401, b'{"error":"unauthorized"}')
                return False
            return True

        def do_OPTIONS(self):
            self._send(405, b"")  # CORS 사전요청 거부

        def do_GET(self):
            if not self._allowed():
                return
            if self.path.rstrip("/") in ("", "/health"):
                return self._send(200, b'{"ok":true,"server":"hyeonsang"}')
            self._send(405, b"")  # 서버 푸시(SSE)는 사용하지 않음

        def do_DELETE(self):
            if not self._allowed():
                return
            self._send(200)

        def do_POST(self):
            if not self._allowed():
                return
            if not self.path.startswith("/mcp"):
                return self._send(404, b"")
            n = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(n).decode("utf-8"))
            except Exception:
                return self._send(400, b'{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"parse error"}}')
            resp = handle_any(payload)
            if resp is None:
                return self._send(202)
            self._send(200, json.dumps(resp, ensure_ascii=False).encode("utf-8"))

        def log_message(self, fmt, *a):
            log("http:", fmt % a)

    log(f"hyeonsang MCP {__version__} (http) → http://{host}:{port}/mcp")
    ThreadingHTTPServer((host, port), H).serve_forever()


def selftest(seq="718"):
    """설치 점검: 라이브러리, 한글 폰트, 사이트 접속, PowerPoint."""
    ok = True
    def line(flag, msg):
        nonlocal ok
        ok = ok and flag
        print(("[OK]   " if flag else "[FAIL] ") + msg)
    print(f"Python {sys.version.split()[0]} · {sys.executable}")
    for mod, pip in [("pptx", "python-pptx"), ("PIL", "pillow")]:
        try:
            __import__(mod); line(True, f"{pip} 설치됨")
        except Exception:
            line(False, f"{pip} 없음 → pip install {pip}")
    from hyeonsang import media, deck, site
    line(media.fitz is not None, "pymupdf 설치됨 (지침서 읽기)" if media.fitz else "pymupdf 없음 → pip install pymupdf")
    line(bool(deck.FONT_REG), f"한글 폰트: {deck.FONT_REG}")
    line(True, f"결과 폴더 기본값: {tools.DEFAULT_OUT}")
    try:
        c = site.Client()
        url = f"{site.BASE}/view/viewDetailCptt.do?cpttMstSeq={seq}"
        c.get(url)
        works, _ = site.parse_winners(c.post_json("/view/viewDetailCpttWin.ajax", {"cpttMstSeq": seq}, url))
        line(len(works) > 0, f"project.seoul.go.kr 접속 · 공모 {seq} 당선작 {len(works)}개 확인")
    except Exception as e:
        line(False, f"사이트 접속 실패: {e}")
    if sys.platform == "win32":
        import shutil
        line(True, "PDF 변환: PowerPoint 가 있으면 PowerPoint, 없으면 Pillow 대체본 (powershell " + ("있음" if shutil.which("powershell") else "없음") + ")")
    print("\n결과: " + ("모두 정상" if ok else "위 [FAIL] 항목을 해결하세요"))
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.exit(selftest())
    if "--http" in sys.argv:
        i = sys.argv.index("--http")
        port = int(sys.argv[i + 1]) if len(sys.argv) > i + 1 else 8848
        if "--public" in sys.argv:
            tok = os.environ.get("HYEONSANG_TOKEN", "")
            if len(tok) < 16:
                sys.exit("--public 은 긴 무작위 토큰이 필요합니다. 환경변수 HYEONSANG_TOKEN(16자 이상)을 설정하세요.")
            serve_http(port, "0.0.0.0", tok)
        else:
            serve_http(port, "127.0.0.1")
    else:
        serve_stdio()
