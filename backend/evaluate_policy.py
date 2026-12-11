"""Check policy excerpts and abstention against the local archive."""

from time import perf_counter

from backend.policy import answer_policy, normalize
from backend.policy_model import select_excerpts, verify_excerpts
from domain.projects import source_config
from retrieval.evaluate import CASES


def main():
    cases = CASES + (
        ("beijing_2027", "入职后每月的住房补贴具体是多少？", None, None, None),
        ("beijing_2026", "仅凭我的昵称能确认我具备报考资格吗？", None, None, None),
    )
    passed = 0
    for source, question, kind, page, phrase in cases:
        start = perf_counter()
        project = source_config(source)["project"]["name"]
        if source == "beijing_2027" and phrase == "最低生活保障":
            kind, phrase = "报考指南", "办理减免手续"
        response = answer_policy(question, project, select_excerpts, verify_excerpts)
        if response["status"] == "generator_unavailable":
            raise SystemExit("请先配置并启动本地生成模型")
        if any(row["project"] != project for row in response["candidates"]):
            raise SystemExit("候选片段混入其他项目")
        if phrase is None:
            ok = response["status"] == "insufficient_evidence"
        else:
            expected = ("判断推理", "资料分析") if phrase == "行政职业能力测验" else (phrase,)
            quotes = [
                normalize(item["quote"])
                for item in response["excerpts"]
                if item["citation"]["type"] == kind
                and (page is None or item["citation"]["page"] == page)
            ]
            ok = all(any(term in quote for quote in quotes) for term in expected)
        passed += int(ok)
        print(f"{'通过' if ok else '未通过'} {source} {question} · {response['status']} · {perf_counter()-start:.1f}s")
    print(f"{passed}/{len(cases)}")
    return int(passed != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
