"""A stand-in OpenAI-compatible server for tests: /v1/models and /v1/chat/completions.

Always answers with the first event ID it sees in the prompt and cause "cant_tell", which is a
well-formed (usually wrong) answer. Usage: python tests/fake_openai_server.py --port 8000
"""
import argparse
import http.server
import json
import re


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, obj):
        out = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        self._send({"data": [{"id": "fake"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        user = body["messages"][-1]["content"]
        m = re.search(r"\b(E\d+)\b", user)
        answer = {"first_fault": m.group(1) if m else "NONE", "cause": "cant_tell", "evidence": []}
        self._send({"choices": [{"message": {"content": json.dumps(answer)}}],
                    "usage": {"prompt_tokens": len(user) // 4, "completion_tokens": 20}})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    http.server.ThreadingHTTPServer(("127.0.0.1", ap.parse_args().port), Handler).serve_forever()
