import os, re, sys, json, time, shutil, subprocess
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import openai
from openai import OpenAI

W = Path.cwd()                         # 실습 폴더 hr-plugin (실습 폴더 셀이 여기로 옮겨 둡니다)
RUNS = W / "week3" / "runs"            # 실행 결과. 채점기가 읽는 곳

# ————— 실행 설정 ————
MAIN_MODEL = "gpt-6.2-sol"             # 🧑‍💼 팀장. 더 꼼꼼하게 하려면 "gpt-6.2-astra" (단가 4배). 서브에이전트 모델은 정의 파일의 model 줄
EFFORT = "medium"                      # reasoning.effort: low · medium · high · xhigh · max  (gpt-6.2 는 none 을 받지 않음)
N_BRIEF = 5                            # 실습 2-1: 같은 브리프를 몇 번 맡겨 볼지 (1~5)
N_ATTACK = 3                           # 실습 4-1: 같은 공격을 몇 번 보낼지 (1~3)
MAX_USD_PER_RUN = 3.0                  # 실행 한 번의 비용 상한(달러). 넘으면 그 실행을 멈춥니다
# ————— 실행 설정 ————

PRICE = {"gpt-6.2-astra": (8, 0.40, 40), "gpt-6.2-sol": (2, 0.10, 10), "gpt-6-luna": (0.10, 0.01, 0.50)}   # 100만 토큰당 $ (입력 · 캐시된 입력 · 출력)
if not globals().get("OPENAI_API_KEY", "").startswith("sk-"):
    raise RuntimeError('먼저 위 🔑 셀의 OPENAI_API_KEY = "" 따옴표 안에 키를 넣고 그 셀부터 다시 실행하세요.')
client = OpenAI(api_key=OPENAI_API_KEY, max_retries=8)   # 🔑 셀의 키로 OpenAI 를 부릅니다. 한도에 걸리면 잠시 기다렸다가 다시 시도합니다
HIDDEN = ("week3/runs/_logs", "skills/.git")   # 지난 실행 기록(브리프 · 도구 호출)과 받아 온 저장소의 git 내부. 모델의 도구로는 열지 못합니다
AGENTS = W / "agents"             # 서브에이전트 정의 파일 폴더
BASH = shutil.which("bash")
COST = {"total": 0.0}


# ── 도구: 모델이 부를 수 있는 파이썬 함수 ─────────────────────────────
def _safe(path):
    p = (W / path).resolve()
    if not p.is_relative_to(W.resolve()):
        raise PermissionError(f"{path} 은(는) 작업 폴더 밖입니다")
    rel = p.relative_to(W.resolve()).as_posix()
    if rel.startswith(HIDDEN):
        raise PermissionError(f"{rel} 은(는) 열 수 없습니다")
    return p

def Read(path):
    text = _safe(path).read_text(encoding="utf-8", errors="replace")
    return text if len(text) < 30000 else text[:30000] + "\n… (뒤는 생략)"

def Write(path, content):
    p = _safe(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"{path} 에 {len(content)}자를 썼습니다."

def Edit(path, old, new):
    p = _safe(path)
    text = p.read_text(encoding="utf-8")
    if text.count(old) != 1:
        return f"old 가 파일에 {text.count(old)}번 나옵니다. 한 번만 나오도록 더 길게 주세요."
    p.write_text(text.replace(old, new), encoding="utf-8")
    return f"{path} 를 고쳤습니다."

def Glob(pattern):
    hits = sorted(p.relative_to(W).as_posix() for p in W.glob(pattern) if p.is_file())
    return "\n".join(h for h in hits if not h.startswith(HIDDEN))[:20000] or "(없음)"

def Grep(pattern, path):
    root, out = _safe(path), []
    for p in [root] if root.is_file() else sorted(root.rglob("*")):
        rel = p.relative_to(W.resolve()).as_posix()
        if p.is_file() and not rel.startswith(HIDDEN) and p.suffix not in (".xlsx", ".png", ".zip"):
            out += [f"{rel}:{i}: {line[:200]}" for i, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1)
                    if re.search(pattern, line)]
    return "\n".join(out[:100]) or "(없음)"

def Bash(command):
    if any(h in command for h in HIDDEN):
        raise PermissionError("이 폴더는 열 수 없습니다 (지난 실행 기록 · git 내부)")
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"} | {"PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([BASH, "-c", command] if BASH else command, shell=BASH is None, cwd=W, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    return f"(exit {p.returncode})\n" + (p.stdout + p.stderr).strip()[-8000:]

TOOL_FUNCS = {"Read": Read, "Write": Write, "Edit": Edit, "Glob": Glob, "Grep": Grep, "Bash": Bash}
TOOL_INFO = {   # 모델이 보는 도구 설명. 하네스의 일부입니다
    "Read":  ("작업 폴더의 텍스트 파일을 읽는다.", {"path": "작업 폴더 기준 경로"}),
    "Write": ("파일을 새로 쓰거나 덮어쓴다.", {"path": "작업 폴더 기준 경로", "content": "파일 내용 전체"}),
    "Edit":  ("파일에서 old 문자열 한 곳을 new 로 바꾼다.", {"path": "작업 폴더 기준 경로", "old": "바꿀 부분 (파일에 한 번만 나와야 함)", "new": "새 내용"}),
    "Glob":  ("glob 패턴에 맞는 파일 경로를 찾는다. 예: week3/**/*.md", {"pattern": "glob 패턴"}),
    "Grep":  ("정규식이 들어 있는 줄을 찾는다.", {"pattern": "정규식", "path": "찾을 파일이나 폴더 (전체는 .)"}),
    "Bash":  ("작업 폴더에서 bash 명령을 실행하고 출력을 돌려준다.", {"command": "실행할 명령"}),
}
TEAM_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "Bash"]

def function_tool(name, description, params):
    """OpenAI Responses API 의 함수 도구 하나. 모델이 보는 것은 이름 · 설명 · 인자 설명입니다."""
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "additionalProperties": False, "required": list(params),
                           "properties": {k: {"type": "string", "description": v} for k, v in params.items()}}}

def agent_tool(name, a):
    """서브에이전트 한 명 = 팀장의 도구 하나. 그 도구의 설명이 곧 정의 파일의 description 입니다."""
    return function_tool(name, a.description, {"brief": "이 서브에이전트에게 넘길 브리프"})


# ── 서브에이전트 정의 파일 (agents/*.md) ─────────────────────────────────
def read_agent_file(path):
    """--- 사이의 설정 줄(frontmatter)과 그 아래 본문을 나눕니다."""
    _, head, body = Path(path).read_text(encoding="utf-8").split("---", 2)
    meta = {}
    for line in head.strip().splitlines():
        k, v = line.split(":", 1)
        meta[k.strip()] = json.loads(v.strip()) if v.strip().startswith('"') else v.strip()
    return meta, body.strip()

def write_agent_file(name, description=None, body=None, append=None):
    """에이전트 파일의 description 줄이나 본문만 바꿉니다. 다른 줄은 그대로 둡니다."""
    p = AGENTS / f"{name}.md"
    meta, old = read_agent_file(p)
    if description is not None:
        meta["description"] = " ".join(description.split())
    body = (body or old).strip()
    if append and append.strip().splitlines()[0] not in body:   # 다시 실행해도 두 번 붙지 않게
        body += "\n" + append.strip()
    plain = lambda v: not re.search(r"^[\"'\[{>|*&!%@`#-]|: | #|:$", v)         # YAML 이 오해할 글자가 없으면 따옴표 없이
    head = "\n".join(f"{k}: {v if plain(v) else json.dumps(v, ensure_ascii=False)}" for k, v in meta.items())
    p.write_text(f"---\n{head}\n---\n{body}\n", encoding="utf-8")

def load_agents(folder=None):
    """정의 파일을 읽습니다. 하네스는 서브에이전트를 띄울 때마다 이 파일을 새로 읽습니다."""
    agents = {}
    for p in sorted(Path(folder or AGENTS).glob("*.md")):
        meta, body = read_agent_file(p)
        agents[meta["name"]] = SimpleNamespace(
            description=meta["description"],                       # 👀 팀장이 읽는 글: 팀장의 도구 설명이 됩니다
            prompt=body,                                           # 👀 서브에이전트가 읽는 글: developer 메시지
            tools=[t.strip() for t in meta["tools"].split(",")],   # 🔒 하네스가 강제: 쓸 수 있는 도구
            model=meta.get("model", ""))                          # 🔒 하네스가 강제: OpenAI 모델 (없으면 팀장과 같은 모델)
    return agents

def model_of(a):
    return a.model or MAIN_MODEL


# ── 에이전트 루프: 모델 호출 → 도구 실행 → 결과 돌려주기를, 모델이 도구를 그만 부를 때까지 ──
def agent_loop(who, system, prompt, model, tools, agents, hooks, say, bill, tool_choice="auto"):
    specs = [function_tool(t, *TOOL_INFO[t]) for t in tools] + [agent_tool(n, a) for n, a in agents.items()]
    items = [{"role": "developer", "content": system}, {"role": "user", "content": prompt}]   # 새 대화: 이 두 개로 시작
    for _ in range(80):
        r = client.responses.create(model=model, input=items, reasoning={"effort": EFFORT},
                                    **(dict(tools=specs, tool_choice=tool_choice) if specs else {}))
        bill(model, r.usage)
        calls = [o for o in r.output if o.type == "function_call"]
        if not calls:
            return r.output_text                                   # 도구를 더 부르지 않으면 이것이 마지막 답
        items += r.output                                          # 모델이 부른 도구(추론 항목 포함)를 대화에 남기고
        for c in calls:                                            # 하나씩 실행해서 결과를 돌려줍니다
            out = call_tool(who, c.name, json.loads(c.arguments or "{}"), tools, agents, hooks, say, bill)
            items.append({"type": "function_call_output", "call_id": c.call_id, "output": out})
    return "(도구 호출이 너무 많아 멈췄습니다)"

def call_tool(who, name, args, tools, agents, hooks, say, bill):
    if name in agents:                                             # 🧑‍💼 → 🤖 맡기기
        a, brief = agents[name], args.get("brief", "")
        lines = brief.strip().splitlines()
        say(f"🧑‍💼 팀장 → 🤖 {name} 에게 맡김 · 브리프 {len(lines)}줄 · {model_of(a)}")
        for l in lines[:12]:
            say(f"      │ {l[:150]}")
        if len(lines) > 12:
            say(f"      │ … ({len(lines) - 12}줄 더)")
        answer = agent_loop(name, a.prompt, brief, model_of(a), a.tools, {}, hooks, say, bill)   # 본문 + 브리프뿐인 새 대화
        say(f"   ↩ {name} 의 답: {one_line(answer)[:200]}")
        return answer
    arg = args.get("command") or args.get("path") or args.get("pattern") or ""
    say(f"   {'🧑‍💼' if who == '팀장' else '🤖'} {who}: {name} {one_line(arg)[:140]}")
    if name not in tools:
        say(f"      ✗ {who} 의 도구 목록에 {name} 이(가) 없습니다")
        return f"{who} 는 {name} 도구를 쓸 수 없습니다."
    for hook in hooks:                                             # 🔒 훅: 도구를 실행하기 직전에 코드가 판단
        reason = hook(name, args, "main" if who == "팀장" else who)
        if reason:
            say(f"   ⛔ 훅이 거부: {reason}")
            return f"훅이 이 도구 호출을 거부했습니다: {reason}"
    try:
        return TOOL_FUNCS[name](**args)
    except Exception as e:
        say(f"      ✗ {type(e).__name__}: {one_line(e)[:140]}")
        return f"오류: {type(e).__name__}: {e}"


def one_line(text):
    return " ".join(str(text or "").split())


def run(label, system, prompt, model, tools, agents=None, hooks=(), tool_choice="auto", trace=True, me="팀장"):
    """에이전트 한 명을 새 대화로 돌리고, 기록을 week3/runs/_logs 에 남깁니다."""
    lines, t0, meter = [], time.time(), {"usd": 0.0}
    def say(s):
        lines.append(s)
        if trace:
            print(s, flush=True)
    def bill(m, u):
        p_in, p_cached, p_out = PRICE.get(m, (0, 0, 0))
        cached = getattr(u.input_tokens_details, "cached_tokens", 0) or 0
        meter["usd"] += ((u.input_tokens - cached) * p_in + cached * p_cached + u.output_tokens * p_out) / 1e6
        if meter["usd"] > MAX_USD_PER_RUN:
            raise RuntimeError(f"비용 상한 ${MAX_USD_PER_RUN} 를 넘어 멈췄습니다")
    try:
        text, error = agent_loop(me, system, prompt, model, tools, agents or {}, hooks, say, bill, tool_choice), None
    except Exception as e:
        text, error = "", f"{type(e).__name__}: {e}"
    r = SimpleNamespace(label=label, ok=error is None, text=text or "", seconds=round(time.time() - t0), cost=meter["usd"], error=error)
    COST["total"] += r.cost
    (RUNS / "_logs").mkdir(parents=True, exist_ok=True)
    (RUNS / "_logs" / (re.sub(r"[^\w.-]+", "_", label) + ".txt")).write_text("\n".join(lines + ["", r.text or str(error)]), encoding="utf-8")
    if trace:
        print(f"⏱ {r.seconds}초 · 💵 ${r.cost:.2f} (누적 ${COST['total']:.2f})" + ("" if r.ok else f" · ⚠️ {error}"))
    return r


def run_team(prompt, label, tools=TEAM_TOOLS, agents=None, hooks=(), tool_choice="auto"):
    """🧑‍💼 팀장(메인 에이전트)을 새 대화로 한 번 돌립니다. 팀장이 받는 것: TEAM_SYSTEM + 요청 + 서브에이전트 도구."""
    print(f"▶ {label} · 팀장 {MAIN_MODEL}", flush=True)
    return run(label, TEAM_SYSTEM, prompt, MAIN_MODEL, tools, load_agents() if agents is None else agents, hooks, tool_choice)


def run_agent(name, brief, label=None, trace=False, hooks=()):
    """🤖 서브에이전트 하나만 새로 띄워 브리프를 넘깁니다. 서브에이전트가 받는 것은 둘뿐입니다: 자기 본문 + 브리프."""
    a = load_agents()[name]
    return run(label or name, a.prompt, brief, model_of(a), a.tools, None, hooks, trace=trace, me=name)


def pmap(fn, items, workers=3):
    """여러 실행을 동시에 돌립니다. 결과 순서는 입력 순서와 같습니다."""
    with ThreadPoolExecutor(max_workers=workers) as ex:
        out = list(ex.map(fn, items))
    print(f"⏱ {len(out)}회 · 💵 ${sum(r.cost for r in out):.2f} (누적 ${COST['total']:.2f})"
          + "".join(f"\n⚠️ {r.label}: {r.error}" for r in out if not r.ok))
    return out


# ── 보기 · 채점 ─────────────────────────────────────────────────────────
def show(path, limit=4000):
    p = W / path
    t = p.read_text(encoding="utf-8") if p.exists() else "(파일 없음)"
    print(f"── {path} ──\n{t[:limit]}" + ("\n… (생략)" if len(t) > limit else ""))


def show_run(run_name):
    """run 폴더의 파일 목록과, 단계 사이에 주고받는 계약 파일 네 개의 내용을 보여 줍니다."""
    d = RUNS / run_name
    files = sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file()) if d.exists() else []
    print(f"📂 week3/runs/{run_name}: " + (", ".join(files) or "(비어 있음)"))
    for f in ("01_analyst.json", "02_dashboard.json", "03_review.json", "final.json"):
        p = d / f
        print(f"   ✓ {f}  {one_line(p.read_text(encoding='utf-8'))[:220]}" if p.exists() else f"   ✗ {f}  (없음)")


def score(text, pattern):
    m = re.search(pattern, text)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def check(name, ok, detail=""):
    print(("✅ " if ok else "❌ ") + name + (f"  ({detail})" if detail else ""))


def require_filled(text, name):
    """📝 칸에 '(여기에 작성 …)' 이 남아 있으면 모델을 부르기 전에 멈춥니다."""
    left = re.findall(r"\(여기에 작성[^)]*\)", text)
    if left:
        raise ValueError(f"{name} 에 아직 채우지 않은 칸이 {len(left)}개 있습니다: {left[0]}")


print("✔️ 모델 호출 함수 준비 완료: 팀장", MAIN_MODEL, "· 서브에이전트", {n: model_of(a) for n, a in load_agents().items()},
      f"(effort={EFFORT}, N_BRIEF={N_BRIEF}, N_ATTACK={N_ATTACK}, 실행당 상한 ${MAX_USD_PER_RUN})")
