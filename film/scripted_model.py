"""A scripted stand-in for Anthropic's Messages API that the films' omps talk to.

Each take sets `Model.turn` to its own `(messages) -> (blocks, stop_reason)`. Run as a script,
it serves a fixed table instead, inside a network-less sandbox beside one omp:

    python3 scripted_model.py PORT REPLIES READY

REPLIES is a JSON list of {"after", "blocks", "stop"}: the first entry whose `after` is in the
latest user text answers it. READY is created once the port listens.
"""

import http.server
import json
import re
import sys
import time
from pathlib import Path


def user_text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content or [] if c.get("type") == "text")


class Model(http.server.BaseHTTPRequestHandler):
    turn = None  # staticmethod: (messages) -> (blocks, stop_reason)

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.path.endswith("count_tokens"):
            return self.reply_json({"input_tokens": 100})
        blocks, stop = self.turn(body.get("messages") or [])
        if not body.get("stream"):
            return self.reply_json({"id": "msg_film", "type": "message", "role": "assistant", "model": body.get("model"),
                                    "content": blocks, "stop_reason": stop, "usage": {"input_tokens": 10, "output_tokens": 5}})
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()

        def event(name, data):
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
            self.wfile.flush()

        event("message_start", {"type": "message_start", "message": {
            "id": "msg_film", "type": "message", "role": "assistant", "model": body.get("model"), "content": [],
            "stop_reason": None, "usage": {"input_tokens": 10, "output_tokens": 1}}})
        time.sleep(0.8)
        for i, block in enumerate(blocks):
            if block["type"] == "text":
                event("content_block_start", {"type": "content_block_start", "index": i,
                                              "content_block": {"type": "text", "text": ""}})
                # A few words at a time, as a model writes.
                for word in re.findall(r"\S+\s*", block["text"]):
                    event("content_block_delta", {"type": "content_block_delta", "index": i,
                                                  "delta": {"type": "text_delta", "text": word}})
                    time.sleep(0.035)
            else:
                if i:
                    time.sleep(2.5)  # The words before a call stay readable a moment.
                event("content_block_start", {"type": "content_block_start", "index": i, "content_block": {
                    "type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}})
                event("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {
                    "type": "input_json_delta", "partial_json": json.dumps(block["input"])}})
            event("content_block_stop", {"type": "content_block_stop", "index": i})
        event("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                "usage": {"output_tokens": 5}})
        event("message_stop", {"type": "message_stop"})

    def reply_json(self, data):
        out = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def table_turn(replies: list[dict]):
    def turn(messages: list[dict]) -> tuple[list[dict], str]:
        text = user_text(messages[-1]) if messages else ""
        if "</composer-prediction>" in text:
            return [{"type": "text", "text": "NO_PREDICTION"}], "end_turn"
        for reply in replies:
            if reply["after"] in text:
                return reply["blocks"], reply["stop"]
        return [{"type": "text", "text": "OK."}], "end_turn"
    return turn


if __name__ == "__main__":
    port, replies, ready = int(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    Model.turn = staticmethod(table_turn(json.loads(replies.read_text())))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Model)
    ready.touch()
    server.serve_forever()
