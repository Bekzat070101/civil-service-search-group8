import asyncio
import json

from backend import chat


def ask(monkeypatch, plan, mode=None, history=None, fail_summary=False):
    async def model(client, payload, key):
        if payload.get("tools") == [chat.PLAN_TOOL]:
            yield {"calls": [{"function": {"arguments": json.dumps(plan)}}]}
        elif fail_summary:
            yield {"error": "中断"}
        else:
            yield {"text": "综合结果"}
            yield {"done": True}

    monkeypatch.setattr(chat, "model_events", model)
    request = chat.ChatRequest(question="只看海淀区的呢？", web_search=mode, history=history or [])

    async def read():
        return [json.loads(line) async for line in chat.dispatch(request, "test", None, None, None)]

    return asyncio.run(read())


def test_joint_lookup_partial_failure_and_followup(monkeypatch):
    async def jobs(query, *args):
        assert (query.project, query.degree, query.location) == ("2027 京考", "本科", "海淀")
        raise TimeoutError()

    async def policy(*args):
        return {"text": "公文结果", "citations": [{"mode": "hybrid"}]}

    async def web(*args):
        return {"text": "网页结果", "citations": [{"mode": "web"}] * 12}

    monkeypatch.setattr(chat, "job_lookup", jobs)
    monkeypatch.setattr(chat, "policy_lookup", policy)
    monkeypatch.setattr(chat, "web_lookup", web)
    history = [{"question": "京考", "answer": "岗位", "filters": {"degree": "本科", "project": "2027 京考"}}]
    plan = {"jobs": [{"location": "海淀"}], "policies": [{"project": "京考", "question": "报名"}], "web": "京考"}
    parts = ask(monkeypatch, plan, history=history, fail_summary=True)
    refs = next(part["citations"] for part in parts if "citations" in part)
    assert len(refs) == 12 and {r["mode"] for r in refs} == {"hybrid", "web"}
    text = "".join(part.get("text", "") for part in parts)
    assert all(term in text for term in ("职位库暂不可用", "公文结果", "网页结果"))
    assert parts[-1] == {"done": True}


def test_local_mode_never_calls_web_and_auto_falls_back(monkeypatch):
    calls = []

    async def policy(*args):
        return {"notice": "公文依据不足"}

    async def web(client, key, question):
        calls.append(question)
        return {"text": "网页结果", "citations": [{"mode": "web"}]}

    monkeypatch.setattr(chat, "policy_lookup", policy)
    monkeypatch.setattr(chat, "web_lookup", web)
    plan = {"policies": [{"project": "2027 京考", "question": "报名"}]}
    ask(monkeypatch, plan, False)
    ask(monkeypatch, {**plan, "web": "官网"}, False)
    assert not calls
    ask(monkeypatch, plan)
    assert calls == ["2027 京考报名"]
    ask(monkeypatch, {**plan, "web": "官网"}, True)
    assert calls == ["2027 京考报名", "官网"]


def test_private_query_not_sent_to_web():
    assert "跳过联网" in asyncio.run(chat.web_lookup(None, "test", "手机号 13800000000"))["notice"]
