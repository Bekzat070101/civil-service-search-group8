"""Measure the three retrieval modes against a small, repeatable evidence set."""

from collections import Counter
import re
from time import perf_counter

from domain.projects import source_config
from retrieval.hybrid import search

CASES = (
    ("samr_2027", "国考什么时候开始报名", "招录公告", None, "10月15日"),
    ("samr_2027", "低保家庭要交考试报名费吗", "招录公告", None, "最低生活保障"),
    ("beijing_2026", "留学回国人员可以报考哪些职位", "报考指南", 1, "留学回国人员"),
    ("beijing_2026", "行测题型判断推理资料分析", "公共科目笔试考试大纲", None, "行政职业能力测验"),
    ("beijing_2027", "京考报名时间哪天截止", "招录公告", None, "11月18日"),
    ("beijing_2027", "经济困难考生怎么减免考试费", "招录公告", None, "最低生活保障"),
)
MODES = ("keyword", "semantic", "hybrid")


def main():
    totals = Counter()
    for source, query, kind, page, phrase in CASES:
        project = source_config(source)["project"]["name"]
        results = []
        for mode in MODES:
            start = perf_counter()
            response = search(query, project, mode, 5)
            if response["effective_mode"] != mode:
                raise SystemExit(f"验收需要真实 {mode} 检索，当前已降级")
            rows = response["results"]
            if any(row["project"] != project for row in rows):
                raise SystemExit("发现跨项目混入的证据")
            rank = next((rank for rank, row in enumerate(rows, 1)
                         if row["type"] == kind and (page is None or row["page"] == page)
                         and phrase in re.sub(r"\s+", "", row["text"] + row["section"])), None)
            totals[mode] += int(rank is not None)
            results.append(f"{mode} 第{rank}位" if rank else f"{mode} 未命中")
            results[-1] += f"（{(perf_counter() - start)*1000:.0f}ms）"
        print(f"{source} {query} · {' / '.join(results)}")
    print("Hit@5", {mode: f"{totals[mode]}/{len(CASES)}" for mode in MODES})


if __name__ == "__main__":
    main()
