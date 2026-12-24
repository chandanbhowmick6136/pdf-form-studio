import http.server
import json
import mimetypes
import os
import sys
import urllib.parse
from typing import Any, Dict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.cli_ipc import OUTPUT_DIR, SYMBOLS_DIR, handle_request

SRC_DIR = os.path.join(BASE_DIR, "src")


class StudioAPIHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path

        if path == "/api/health":
            self.send_json({"status": "healthy", "service": "pdf-form-studio-backend"})
            return
        if path == "/api/profiles":
            self.send_json(handle_request({"command": "get_profiles"}))
            return
        if path == "/api/symbols":
            self.send_json(handle_request({"command": "get_symbols"}))
            return
        if path.startswith("/api/files/"):
            rel_path = path[len("/api/files/"):]
            if rel_path.startswith("symbols/"):
                file_path = os.path.join(SYMBOLS_DIR, rel_path[len("symbols/"):])
            elif rel_path.startswith("output/"):
                file_path = os.path.join(OUTPUT_DIR, rel_path[len("output/"):])
            elif rel_path.startswith("assets/"):
                file_path = os.path.join(BASE_DIR, "backend", "assets", rel_path[len("assets/"):])
            else:
                self.send_error(404, "Invalid file scope")
                return
            if os.path.isfile(file_path):
                mime, _ = mimetypes.guess_type(file_path)
                self.send_response(200)
                self.send_header("Content-Type", mime or "application/octet-stream")
                self.send_header("Content-Length", str(os.path.getsize(file_path)))
                self.end_headers()
                with open(file_path, "rb") as f:
                    self.wfile.write(f.read())
                return
            self.send_error(404, "File not found")
            return

        # Serve static frontend from src/
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = os.path.join(SRC_DIR, rel)
        if os.path.isfile(target):
            self.serve_static(target)
            return
        self.send_error(404, "Endpoint not found")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except Exception as e:
            self.send_json({"success": False, "error": f"Invalid JSON: {e}"}, status=400)
            return

        route_cmd_map = {
            "/api/preview-data": "load_data",
            "/api/generate": "generate",
            "/api/save-profile": "save_profile",
            "/api/delete-profile": "delete_profile",
            "/api/analyze-template": "analyze_template",
            "/api/suggest-mappings": "suggest_mappings",
            "/api/preview-card": "preview_card",
            "/api/render-pdf-page": "render_pdf_page",
            "/api/export-subset": "export_subset",
        }
        cmd = route_cmd_map.get(path)
        if not cmd:
            self.send_error(404, "Unknown POST route")
            return

        try:
            res = handle_request({"command": cmd, **payload})
            self.send_json(res, status=200 if res.get("success", True) else 400)
        except Exception as e:
            self.send_json({"success": False, "error": str(e)}, status=500)

    def send_json(self, data: Dict[str, Any], status: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self, filepath: str):
        mime, _ = mimetypes.guess_type(filepath)
        self.send_response(200)
        self.send_header("Content-Type", mime or "text/plain")
        self.send_header("Content-Length", str(os.path.getsize(filepath)))
        self.end_headers()
        with open(filepath, "rb") as f:
            self.wfile.write(f.read())


def run_server(port: int = 8765):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), StudioAPIHandler)
    print(f"PDF Form Studio Backend listening on http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run_server()
