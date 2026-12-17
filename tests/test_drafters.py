"""Drafter backends, exercised over real HTTP against a local stub server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from test_extract import ABSTRACT, comparison

from ctxbio.drafters import (
    ClaudeDrafter,
    DraftError,
    OllamaDrafter,
    OpenAICompatibleDrafter,
    make_drafter,
    parse,
    schema,
)
from ctxbio.extract import DraftSet, draft_claims

GOOD = DraftSet(comparisons=[comparison()]).model_dump_json()


class Stub:
    """A one-route HTTP server that records requests and returns a canned body."""

    def __init__(self, reply):
        self.requests = []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers["Content-Length"])
                stub.requests.append(
                    (self.path, dict(self.headers), json.loads(self.rfile.read(length)))
                )
                body = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


@pytest.fixture
def stub():
    servers = []

    def start(reply):
        s = Stub(reply)
        servers.append(s)
        return s

    yield start
    for s in servers:
        s.close()


def test_schema_is_inlined_and_closed():
    text = json.dumps(schema())
    assert "$ref" not in text and "$defs" not in text
    item = schema()["properties"]["comparisons"]["items"]
    assert item["additionalProperties"] is False
    assert set(item["required"]) == set(item["properties"])


def test_parse_tolerates_wrappers_but_not_bad_json():
    assert parse(GOOD)[0].point_estimate == 0.75
    assert len(parse("<think>hmm</think>```json\n" + GOOD + "\n```")) == 1
    with pytest.raises(DraftError):
        parse("no json here")
    with pytest.raises(DraftError):
        parse('{"comparisons": [{"outcome": "x"}]}')


def test_ollama_local_request_and_verified_claim(stub):
    server = stub({"message": {"role": "assistant", "content": GOOD}})
    drafter = OllamaDrafter("qwen3:4b", base_url=server.url)
    (draft,) = draft_claims(ABSTRACT, source_id="10.5555/q", drafter=drafter)
    assert draft.accepted and draft.model == "ollama:qwen3:4b"
    path, _, body = server.requests[0]
    assert path == "/api/chat" and body["format"] == schema() and body["stream"] is False
    assert body["options"] == {"temperature": 0} and body["think"] is False
    assert body["messages"][1]["content"].startswith("Abstract:")


def test_openai_compatible_sends_schema_and_key_from_env(stub, monkeypatch):
    server = stub({"choices": [{"finish_reason": "stop", "message": {"content": GOOD}}]})
    drafter = OpenAICompatibleDrafter(
        "local-model", base_url=server.url + "/v1", api_key_env="TEST_DRAFTER_KEY"
    )
    with pytest.raises(DraftError):
        drafter.draft(ABSTRACT)  # key variable not set
    monkeypatch.setenv("TEST_DRAFTER_KEY", "secret-value")
    assert drafter.draft(ABSTRACT, {"outcome": "mortality"})[0].ci_high == 0.96
    path, headers, body = server.requests[0]
    assert path == "/v1/chat/completions"
    assert headers["Authorization"] == "Bearer secret-value"
    assert body["response_format"]["json_schema"]["schema"] == schema()
    assert "secret-value" not in json.dumps(body)
    local = OpenAICompatibleDrafter("m", base_url=server.url + "/v1")
    local.draft(ABSTRACT)
    assert "Authorization" not in server.requests[-1][1]


def test_unreachable_server_and_backend_choice():
    with pytest.raises(DraftError, match="ollama pull"):
        OllamaDrafter("m", base_url="http://127.0.0.1:9", timeout=2).draft(ABSTRACT)
    assert make_drafter().name == "ollama:qwen3:4b"
    assert isinstance(make_drafter("claude"), ClaudeDrafter)
    with pytest.raises(ValueError):
        make_drafter("openai", model="m")
