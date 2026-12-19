import asyncio
import json

import httpx

from backend.chat import ChatRequest, model_events
from backend.policy_tools import Citation


def stream(urls, web=True):
    def respond(request):
        annotations = [{"type": "url_citation", "url_citation": {"url": url}} for url in urls]
        chunks = [{"content": "回答"}, {"annotations": annotations}]
        lines = ["data: " + json.dumps({"choices": [{"delta": delta}]}) for delta in chunks]
        return httpx.Response(200, text="\n".join(lines + ["data: [DONE]"]))

    async def run():
        payload = {"tools": [{"type": "deepseek_web_search"}]} if web else {}
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return [part async for part in model_events(client, payload, "test")]

    return asyncio.run(run())


def test_web_sources_arrive_after_text():
    parts = stream(["javascript:alert(1)", "https://user@example.com/", "https://example.com/#1",
                    "https://example.com/#2", "https://[invalid"])
    assert parts[0] == {"text": "回答"} and parts[-1] == {"done": True}
    source, = parts[1]["citations"]
    assert Citation.model_validate(source).mode == "web"
    assert source["section"] == "example.com"


def test_no_sources_warning_only_in_web_mode():
    assert "未返回可核验" in stream([])[1]["text"]
    assert not ChatRequest(question="如何备考").web_search
    assert stream([], web=False) == [{"text": "回答"}, {"done": True}]


def test_source_limit_matches_history():
    assert len(stream([f"https://example.com/{n}" for n in range(20)])[1]["citations"]) == 12
