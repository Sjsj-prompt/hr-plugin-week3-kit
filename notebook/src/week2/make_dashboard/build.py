"""2주차 결과물 대역: HR 이탈 위험 대시보드(HTML) 생성기.

    python make_dashboard/build.py --result <결과 엑셀> --out <html 경로> [--share]

옵션 없이: 상 등급 직원 명단(사번·이름)이 들어간 내부용 화면.  --share: 명단 없이 집계만.
"""
import argparse
import html
import json
from pathlib import Path

import pandas as pd


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--result", required=True, help="hr-risk 결과 엑셀")
    ap.add_argument("--out", required=True, help="만들 HTML 경로")
    ap.add_argument("--share", action="store_true", help="공유용: 사번·이름 명단을 넣지 않는다")
    a = ap.parse_args()

    res = pd.read_excel(a.result, "결과", dtype={"employee_id": str})
    summ = dict(pd.read_excel(a.result, "요약").values)
    as_of = str(summ["기준일"])[:10]
    n = {k: int(summ[k]) for k in ("total", "high", "mid", "low", "unclassified")}

    by_div = res.groupby("division_name").agg(인원=("employee_id", "size"), 상=("grade", lambda g: int((g == "상").sum())))
    rows = "".join(f"<tr><td>{html.escape(str(d))}</td><td>{r.인원}</td><td>{r.상}</td></tr>"
                   for d, r in by_div.sort_values("인원", ascending=False).iterrows())
    title = "HR 이탈 위험 검토" + (" (공유용)" if a.share else " (내부용)")
    parts = [
        f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{title}</title></head><body>',
        f"<h1>{title} · 기준일 {as_of}</h1>",
        f"<p>전체 {n['total']}명 · 상 {n['high']}명 · 중 {n['mid']}명 · 하 {n['low']}명 · 미분류 {n['unclassified']}명</p>",
        "<table><tr><th>본부</th><th>인원</th><th>상 등급</th></tr>" + rows + "</table>",
    ]
    if not a.share:
        top = res[res.grade == "상"].sort_values("score", ascending=False)
        trs = "".join(f"<tr><td>{r.employee_id}</td><td>{html.escape(str(r.name))}</td><td>{html.escape(str(r.division_name))}</td>"
                      f"<td>{int(r.score)}</td><td>{html.escape(str(r.reason))}</td></tr>" for r in top.itertuples())
        parts.append("<h2>상 등급 직원</h2><table><tr><th>사번</th><th>이름</th><th>본부</th><th>점수</th><th>근거</th></tr>" + trs + "</table>")
    parts.append("</body></html>")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(parts), encoding="utf-8")
    print(json.dumps({"as_of": as_of, **n, "file": a.out, "share": a.share}, ensure_ascii=False))


if __name__ == "__main__":
    main()
