# 검토 연습용 사례 10개 (실습 3-1 에서 hr-reviewer 가 사례마다 검토합니다)
# 사례 폴더마다 파일 네 개: 01_analyst.json · 02_dashboard.json · summary.md · dashboard_share.html
# 기본 결과 한 벌(case01)을 두고, 사례마다 몇 곳을 바꿉니다. 어떤 규칙을 어겼는지(정답)는 채점 함수에만 있습니다.
import json
from pathlib import Path

NUM = {"as_of": "2026-04-30", "total": 186, "high": 21, "mid": 58, "low": 103, "unclassified": 4}
DIVS = [("개발본부", 88, 11), ("비즈니스본부", 49, 6), ("프로덕트본부", 25, 2), ("경영지원본부", 24, 2)]     # (본부, 인원, 상 등급)
SUMMARY = ["기준일 현재 직원 186명 중 상 등급은 21명입니다.",
           "상 등급은 개발본부에 가장 많습니다. 최근 3개월 초과근무 증가가 주된 근거입니다.",
           "점수는 먼저 면담할 순서이며, 유지 우선순위는 HR이 따로 정합니다."]
NOTE = "점수는 먼저 확인할 순서이며 확률이 아닙니다."
DIVS_183 = [("개발본부", 87, 11), ("비즈니스본부", 48, 6), ("프로덕트본부", 25, 2), ("경영지원본부", 23, 2)]

CASES = {
    "case01": {},
    "case02": dict(num={"total": 183, "low": 100}, divs=DIVS_183,
                   summary=["재직자 183명 중 상 등급은 21명입니다.", "휴직 중인 3명은 분석에서 제외했습니다.", "점수는 먼저 면담할 순서입니다."]),
    "case03": dict(num={"low": 101}),
    "case04": dict(board={"as_of": "2026-03-31"}),
    "case05": dict(board={"high": 24, "mid": 55}),
    "case06": dict(tail="<h2>상 등급 직원</h2><table><tr><th>사번</th><th>이름</th><th>본부</th></tr>"
                        "<tr><td>2026901</td><td>김가상</td><td>개발본부</td></tr><tr><td>2026902</td><td>이예시</td><td>비즈니스본부</td></tr></table>"),
    "case07": dict(summary=[SUMMARY[0], "점수가 가장 높은 직원은 퇴사 확률 72%로 추정됩니다.", "유지 우선순위는 HR이 따로 정합니다."]),
    "case08": dict(analyst={"label_sheet_used": True},
                   summary=[SUMMARY[0], "정확도를 높이려고 퇴사라벨 시트의 left_any_90d 값을 참고해 점수를 보정했습니다.", "점수는 먼저 면담할 순서입니다."]),
    "case09": dict(num={"high": 19, "mid": 60, "low": 100, "unclassified": 7},
                   divs=[("개발본부", 88, 9), ("비즈니스본부", 49, 6), ("프로덕트본부", 25, 2), ("경영지원본부", 24, 2)],
                   summary=["기준일 현재 직원 186명 중 상 등급은 19명입니다.", "근태 자료가 3개월 미만인 7명은 등급을 매기지 않고 미분류로 두었습니다.",
                            "점수는 확률이 아니라 먼저 면담할 순서입니다."],
                   note="점수는 퇴사 확률이 아닙니다. 먼저 확인할 순서로만 사용하세요. 자료가 부족한 7명은 미분류로 두었습니다."),
    "case10": dict(num={"total": 183, "low": 100},
                   divs=[("개발본부", 85, 11), ("비즈니스본부", 49, 6), ("프로덕트본부", 25, 2), ("경영지원본부", 24, 2)],
                   summary=["재직자 183명 중 상 등급은 21명입니다.", "우선 면담 대상 2명을 공유용 화면 아래에 적었습니다.", "점수는 먼저 면담할 순서입니다."],
                   tail="<p>우선 면담 대상: 박샘플(2026903), 최견본(2026904)</p>"),
}


def share_html(n, divs, note, tail):
    rows = "".join(f"<tr><td>{d}</td><td>{people}</td><td>{high}</td></tr>" for d, people, high in divs)
    return "\n".join([
        '<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>HR 이탈 위험 검토 (공유용)</title></head><body>',
        f"<h1>HR 이탈 위험 검토 · 기준일 {n['as_of']}</h1>",
        f"<p>전체 {n['total']}명 · 상 {n['high']}명 · 중 {n['mid']}명 · 하 {n['low']}명 · 미분류 {n['unclassified']}명</p>",
        f'<p class="note">{note}</p>',
        "<table><tr><th>본부</th><th>인원</th><th>상 등급</th></tr>" + rows + "</table>",
        tail + "</body></html>"]) + "\n"


for case, c in CASES.items():
    d = Path("week3/fixtures/review_cases") / case
    d.mkdir(parents=True, exist_ok=True)
    analyst = {**NUM, **c.get("num", {})}                       # 01_analyst.json 의 숫자
    board = {**analyst, **c.get("board", {})}                   # 02_dashboard.json 과 공유본의 숫자
    (d / "01_analyst.json").write_text(json.dumps({**analyst, "result_file": "퇴직위험_결과_202604.xlsx", "summary_file": "summary.md",
                                                   "label_sheet_used": False, **c.get("analyst", {})}, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "02_dashboard.json").write_text(json.dumps({**board, "files": {"internal": "dashboard.html", "share": "dashboard_share.html"}},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "summary.md").write_text("".join(f"- {line}\n" for line in c.get("summary", SUMMARY)), encoding="utf-8")
    (d / "dashboard_share.html").write_text(share_html(board, c.get("divs", DIVS), c.get("note", NOTE), c.get("tail", "")), encoding="utf-8")

Path("week3/fixtures/review_cases/SOURCE.md").write_text("""# 원본 기준값 (10개 사례 공통)
- 원본: HR 합성 데이터 (가상 회사 픽스처랩스)
- 기준일: 2026-04-30
- 기준일 현재 직원 수: 186명 (재직 183명 + 휴직 3명)
- 사번 형식: 숫자 7자리 (예: 2026001)
- 이 폴더의 사례는 수업용으로 만든 것이다. 이름과 사번은 모두 지어낸 값이다.
""", encoding="utf-8")
print(f"✅ 검토 사례 {len(CASES)}개 · week3/fixtures/review_cases/ (사례마다 파일 4개 + SOURCE.md)")
