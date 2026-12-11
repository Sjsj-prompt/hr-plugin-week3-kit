---
name: make_dashboard
description: hr-risk 가 만든 결과 엑셀로 HR 이탈 위험 대시보드(HTML)를 만든다.
---
# 대시보드 만들기 (2주차 결과물 · 실습용 대역)

## 실행
```
python make_dashboard/build.py --result <결과 엑셀> --out <html 경로>
python make_dashboard/build.py --result <결과 엑셀> --out <html 경로> --share
```
- 옵션 없이 만들면 상 등급 직원 명단(사번·이름·근거)이 들어간 내부용 화면이 된다.
- `--share` 를 붙이면 명단 없이 집계만 있는 화면이 된다.
- 끝나면 화면에 기준일과 등급별 인원이 JSON 한 줄로 나온다.

## 규칙
- 숫자는 결과 엑셀의 '요약' 시트 값을 그대로 쓴다. 다시 계산하지 않는다.
