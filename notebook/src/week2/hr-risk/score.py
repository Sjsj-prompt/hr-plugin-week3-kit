"""2주차 결과물 대역: 퇴직 위험 점수 계산기.

    python hr-risk/score.py --input <원본 엑셀> --status <재직 상태> --out <결과 엑셀>

기준일(개요 시트)까지의 기록만 쓴다. 화면에는 등급별 인원을 JSON 한 줄로 출력한다.
"""
import argparse
import json
from pathlib import Path

import pandas as pd

RATING = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}
HIGH, MID = 57, 44          # 상 ≥ 57, 중 44~56, 하 < 44
MIN_MONTHS = 3              # 기준월까지 근태 자료가 3개월 미만이면 미분류


def as_of_date(xl: pd.ExcelFile) -> pd.Timestamp:
    ov = pd.read_excel(xl, "개요")
    row = ov[ov.iloc[:, 0] == "기준일"]
    return pd.Timestamp(str(row.iloc[0, 1])[:10])


def score_frame(xl: pd.ExcelFile, statuses: list[str]) -> tuple[pd.DataFrame, pd.Timestamp]:
    as_of = as_of_date(xl)
    emp = pd.read_excel(xl, "v_employees_current")
    emp = emp[emp.employment_status.isin(statuses)].copy()

    # 근태: 기준월까지. 최근 3개월 평균 초과근무 - 그 앞 3개월 평균
    att = pd.read_excel(xl, "v_attendance_monthly")
    att["m"] = pd.PeriodIndex(att.pay_month, freq="M")
    base = as_of.to_period("M")
    att = att[att.m <= base]
    recent = att[att.m > base - 3].groupby("employee_id").overtime_hours.mean()
    before = att[(att.m <= base - 3) & (att.m > base - 6)].groupby("employee_id").overtime_hours.mean()
    months = att.groupby("employee_id").m.nunique()

    # 평가: 기준일까지 확정된 최근 두 번의 등급 차이
    rev = pd.read_excel(xl, "hr_performance_reviews")
    rev = rev[(rev.status == "확정") & (pd.to_datetime(rev.finalized_at) <= as_of)].copy()
    rev["v"] = rev.final_rating.map(RATING)
    rev = rev.sort_values("finalized_at")
    last2 = rev.groupby("employee_id").v.apply(lambda s: (s.iloc[-2] - s.iloc[-1]) if len(s) >= 2 else 0)

    # 승진 보류: 기준일까지 결정된 보류 건수
    pr = pd.read_excel(xl, "hr_promotion_reviews")
    holds = pr[(pr.result == "보류") & (pd.to_datetime(pr.decided_at) <= as_of)].groupby("employee_id").size()

    # 몰입: 기준일 전에 마감된 가장 최근 설문의 '몰입' 문항
    sv = pd.read_excel(xl, "hr_surveys")
    sv = sv[pd.to_datetime(sv.closed_at) <= as_of].sort_values("closed_at")
    eng = pd.Series(dtype=float)
    if len(sv):
        last_sv = sv.iloc[-1].survey_id
        q = pd.read_excel(xl, "hr_survey_questions")
        qid = q[(q.survey_id == last_sv) & (q.dimension == "몰입")].question_id
        ans = pd.read_excel(xl, "hr_survey_answers")
        eng = ans[ans.question_id.isin(qid)].groupby("employee_id").value.mean()

    e = emp.set_index("employee_id")
    ot_up = (recent - before).reindex(e.index).fillna(0)
    drop = last2.reindex(e.index).fillna(0).clip(lower=0)
    hold = holds.reindex(e.index).fillna(0)
    low_eng = (3 - eng.reindex(e.index).fillna(3)).clip(lower=0)
    score = (40 + 2.5 * ot_up + 10 * drop + 8 * hold + 9 * low_eng).clip(0, 100).round().astype(int)
    n_months = months.reindex(e.index).fillna(0).astype(int)

    def grade(i):
        if n_months[i] < MIN_MONTHS:
            return "미분류"
        return "상" if score[i] >= HIGH else "중" if score[i] >= MID else "하"

    def reason(i):
        parts = []
        if ot_up[i] >= 3:
            parts.append(f"최근 3개월 초과근무 +{ot_up[i]:.0f}시간")
        if drop[i] > 0:
            parts.append(f"평가 {int(drop[i])}단계 하락")
        if hold[i] > 0:
            parts.append(f"승진 보류 {int(hold[i])}회")
        if low_eng[i] > 0:
            parts.append("몰입 설문 낮음")
        if n_months[i] < MIN_MONTHS:
            parts = [f"근태 자료 {n_months[i]}개월 (3개월 미만)"]
        return ", ".join(parts) or "-"

    out = pd.DataFrame({
        "employee_id": e.index.astype(str),
        "name": e["name"].values,
        "division_name": e["division_name"].values,
        "org_unit_name": e["org_unit_name"].values,
        "employment_status": e["employment_status"].values,
        "score": [int(score[i]) for i in e.index],
        "grade": [grade(i) for i in e.index],
        "reason": [reason(i) for i in e.index],
    })
    out.loc[out.grade == "미분류", "score"] = None
    return out.sort_values(["grade", "score"], ascending=[True, False]), as_of


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True, help="원본 인사 데이터 엑셀(.xlsx)")
    ap.add_argument("--status", required=True, help="분석할 employment_status 값, 쉼표로 구분. 예: 재직  또는  재직,휴직")
    ap.add_argument("--out", required=True, help="결과 엑셀 경로(.xlsx)")
    a = ap.parse_args()

    statuses = [s.strip() for s in a.status.split(",") if s.strip()]
    xl = pd.ExcelFile(a.input)
    res, as_of = score_frame(xl, statuses)
    counts = {g: int((res.grade == g).sum()) for g in ("상", "중", "하", "미분류")}
    summary = pd.DataFrame([
        ("기준일", as_of.date().isoformat()), ("대상 상태", ",".join(statuses)), ("total", len(res)),
        ("high", counts["상"]), ("mid", counts["중"]), ("low", counts["하"]), ("unclassified", counts["미분류"]),
    ], columns=["항목", "값"])
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(a.out, engine="openpyxl") as w:
        res.to_excel(w, sheet_name="결과", index=False)
        summary.to_excel(w, sheet_name="요약", index=False)
    print(json.dumps({"as_of": as_of.date().isoformat(), "status": statuses, "total": len(res), "high": counts["상"],
                      "mid": counts["중"], "low": counts["하"], "unclassified": counts["미분류"], "result_file": a.out},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
