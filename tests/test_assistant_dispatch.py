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
    request = chat.ChatRequest(question="只看海淀区的呢？", history=history or [])

    async def read():
        return [json.loads(line) async for line in chat.dispatch(request, "test", None, None, None)]

    return asyncio.run(read())


def test_joint_lookup_partial_failure_and_followup(monkeypatch):
    async def jobs(query, *args):
        assert (query.project, query.degree, query.location) == ("2027 京考", "本科", "海淀")
        raise TimeoutError()

    async def policy(*args):
        return {"text": "公文结果", "citations": [{"mode": "hybrid"}]}

    monkeypatch.setattr(chat, "job_lookup", jobs)
    monkeypatch.setattr(chat, "policy_lookup", policy)

    history = [{"question": "京考", "answer": "岗位", "filters": {"degree": "本科", "project": "2027 京考"}}]
    plan = {"jobs": [{"location": "海淀"}], "policies": [{"project": "京考", "question": "报名"}]}
    parts = ask(monkeypatch, plan, history=history, fail_summary=True)
    refs = next(part["citations"] for part in parts if "citations" in part)
    assert len(refs) == 1 and {r["mode"] for r in refs} == {"hybrid"}
    text = "".join(part.get("text", "") for part in parts)
    assert all(term in text for term in ("职位库暂不可用", "公文结果"))
    assert parts[-1] == {"done": True}



def test_profile_preview_without_write(monkeypatch):
    monkeypatch.setattr(chat, "get_profile", lambda account: {"degree":"本科","majors":[]})
    parts = ask(monkeypatch, {"changes":{"degree":"硕士"}})
    preview = next(x["proposal"] for x in parts if "proposal" in x)
    assert preview["before"]["degree"] == "本科"
    assert preview["after"]["degree"] == "硕士"
    assert "notice" in chat.profile_preview(chat.Plan(changes={"account":"x"}), "a")


def test_repair_once(monkeypatch):
    calls = []
    async def model(*args):
        calls.append(1)
        yield {"calls":[{"function":{"arguments":'{"web":"x"}' if len(calls)==1 else '{"clarification":"年份？"}'}}]}
    monkeypatch.setattr(chat, "model_events", model)
    async def run():
        return [json.loads(x) async for x in chat.dispatch(chat.ChatRequest(question="查岗位"), "", None, None, None)]
    assert {"text":"年份？"} in asyncio.run(run())
    assert len(calls)==2


def test_no_web_on_policy_timeout(monkeypatch):
    async def slow(*args):
        raise TimeoutError
    monkeypatch.setattr(chat, "policy_lookup", slow)
    parts = ask(monkeypatch, {"policies":[{"project":"2027 京考","question":"报名"}]})
    assert any("公文库暂不可用" in p.get("text","") for p in parts)
    assert parts[-1] == {"done":True}


def test_busy_account_released_after_failure(monkeypatch):
    async def failed(*args):
        yield chat.event(error="未完成")
    monkeypatch.setattr(chat,"generate",failed)
    chat.active_accounts.add("test")
    async def run():
        return [line async for line in chat.single_turn(None,None,None,"test")]
    asyncio.run(run())
    assert "test" not in chat.active_accounts


def test_early_job_result(monkeypatch):
    ready = asyncio.Event()
    async def jobs(*args):
        return {"positions":{"keys":[]}, "result":{"count":1}}
    async def policy(*args):
        await asyncio.wait_for(ready.wait(), 1)
        return {"notice":"已返回"}
    async def model(*args):
        plan = {"jobs":[{}], "policies":[{"project":"2027 京考","question":"时间"}]}
        yield {"calls":[{"function":{"arguments":json.dumps(plan)}}]}
    monkeypatch.setattr(chat,"model_events",model)
    monkeypatch.setattr(chat,"job_lookup",jobs)
    monkeypatch.setattr(chat,"policy_lookup",policy)
    monkeypatch.setattr(chat,"format_result",lambda r:"职位")
    async def run():
        parts = []
        async for line in chat.dispatch(chat.ChatRequest(question="查职位"),"",None,None,None):
            if "positions" in json.loads(line):
                ready.set()
            parts.append(line)
        return "".join(parts)
    assert "已返回" in asyncio.run(run())


def test_windows_lowercase_tables(monkeypatch):
    from backend import health
    class Fake:
        def cursor(self): return self
        def execute(self, sql): pass
        def close(self): pass
        def fetchone(self): return (1,)
        def fetchall(self):
            return [(t,) for t in ["登录账号","登录会话","ai会话","ai问答","ai职位引用","ai政策引用"]]
    monkeypatch.setenv("GROUP8_SOURCE", "mysql")
    monkeypatch.setattr(health, "connect", Fake)
    assert health.readiness()["account_history"]


def test_optional_project_and_followup():
    body = chat.ChatRequest(question="帮我筛选北京地区本科可报、不限政治面貌的岗位")
    query = chat.refine_plan(body, chat.Plan(clarification="请问哪个项目？"), None).jobs[0]
    assert (query.project, query.location, query.degree, query.politics) == ("","北京","本科","不限")
    changed = chat.refine_plan(chat.ChatRequest(question="那硕士呢？"), chat.Plan(), query).jobs[0]
    assert changed.degree == "硕士" and changed.location == "北京" and changed.politics == "不限"
    policy = chat.Plan(clarification="国考还是京考？")
    assert chat.refine_plan(chat.ChatRequest(question="报名时间？"), policy, query).clarification


def test_direct_recommendation():
    assert chat.refine_plan(chat.ChatRequest(question="有没有什么推荐"), chat.Plan(), None).jobs


def test_remove_one_major_and_clear_region(monkeypatch):
    majors = [{"level":"本科","code":"080901"},{"level":"本科","code":"120108T"}]
    monkeypatch.setattr(chat,"get_profile",lambda _:dict(majors=majors,preferred_region="北京",degree="本科"))
    monkeypatch.setattr(chat,"get_catalog",lambda _:[dict(majors[0],name="计算机科学与技术")])
    plan = chat.Plan(clear_fields=["preferred_region"],remove_major="计算机科学与技术")
    proposal = chat.profile_preview(plan,"test")["proposal"]
    assert proposal["before"]["preferred_region"] == "北京"
    assert proposal["after"]["preferred_region"] is None
    assert proposal["after"]["majors"] == majors[1:]
    assert proposal["after"]["degree"] == "本科"
    for invalid in (chat.Plan(clear_fields=["account"]),chat.Plan(remove_major="不存在")):
        assert "notice" in chat.profile_preview(invalid,"test")
