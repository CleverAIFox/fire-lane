"""
test_naviweight.py — **출동 중에 끊기는 것이 없는가**를 관문이 실제로 무는가.
(PLAN §13 W13-3 · W13-4 · DECISIONS §312 · §313)

── 왜 이 파일이 생겼나 (2026-09-29) ────────────────────────────
W13-4 는 「지하·산간에서 지도 글자가 사라진다」였다. 원인은 `GLYPHS` 상수 하나가
`demotiles.maplibre.org` 를 가리킨 것이고, **그것을 보는 검사가 하나도 없었다.**
누가 내일 다른 CDN 을 하나 더 붙여도 아무도 안 운다.

★ 그래서 무는 것은 「지금 초록인가」가 아니라 **「밖에 기대는 것이 늘면 빨개지는가」**다.
  그리고 오프라인은 **셋이 다 있어야** 성립한다 — 글자 · 서비스 워커 · 없는 주소의 문.
  하나만 빠져도 「대체로 된다」가 되고, 그것은 출동에서 「안 된다」와 같다.

IN    tools/naviweight.py · web/navi/** · web/fonts/** · web/404.html
OUT   없음
밖    **바이트를 안 센다** — 무엇을 쪼갤지는 사람이 정한다(원칙 ⑥).
      **브라우저를 안 띄운다** — 서비스 워커가 실제로 캐시하는가는 관문 밖이고,
      그 사실은 `tools/naviweight.py` 의 `밖` 칸이 든다.
      **글자가 예쁜가는 안 본다** — 글꼴 선택은 사람의 판단이다.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAVI = ROOT / "web" / "navi"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_t", ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    return m


NW = _load("naviweight")


# ── ① 밖에 기대는 것 ───────────────────────────────────────────

def test_every_outside_host_is_declared_with_a_reason():
    """선언 없는 바깥 의존이 없다. **사유 없는 이름은 선언이 아니다.**"""
    for host in NW.hosts():
        assert host in NW.ALLOWED, f"`{host}` 가 선언에 없다"
        assert len(NW.ALLOWED[host]) > 30, f"`{host}` 의 사유가 너무 짧다 — 무엇이 죽는지 적어라"


def test_the_two_that_broke_offline_are_gone():
    """★ W13-4 의 실물. 이 둘이 돌아오면 지하에서 도로 이름이 사라진다."""
    h = NW.hosts()
    assert "demotiles.maplibre.org" not in h, "지도 글자가 다시 남의 서버로 갔다"
    assert "cdn.jsdelivr.net" not in h, "글꼴 CSS 가 다시 외부 CDN 으로 갔다"


def test_a_new_outside_host_turns_it_red(tmp_path: Path, monkeypatch):
    """★ 반대 방향. 없으면 **항상 통과하는 검사**가 된다(§69)."""
    fake = tmp_path / "navi"
    (fake / "src").mkdir(parents=True)
    (fake / "src" / "x.ts").write_text('const U = "https://evil.example.com/a";\n', encoding="utf-8")
    (fake / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(NW, "NAVI", fake)
    # ★ 2026-10-03. 종전 `"evil.example.com" in NW.hosts()`. `hosts()` 는 호스트
    #   **목록**이라 `in` 이 정확 일치인데, 꼴만 보면 부분문자열 검사와 구별이
    #   안 된다(CodeQL `py/incomplete-url-substring-sanitization`). 정확 일치를
    #   정확 일치로 적는다 — 덤으로 `a.evil.example.com` 이 들어와도 안 속는다.
    assert any(h == "evil.example.com" for h in NW.hosts()), "새 바깥 호스트를 못 잡는다"


def test_a_commented_out_url_is_not_counted(tmp_path: Path, monkeypatch):
    """★ 주석의 옛 주소를 호출로 세면, 왜 걷었는지를 적을 수가 없게 된다."""
    fake = tmp_path / "navi"
    (fake / "src").mkdir(parents=True)
    (fake / "src" / "x.ts").write_text(
        " * 종전에는 https://demotiles.maplibre.org 였다 — 걷었다\n// https://a.b\nconst A = 1;\n",
        encoding="utf-8")
    (fake / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(NW, "NAVI", fake)
    assert NW.hosts() == {}, "주석에 적힌 주소를 호출로 센다"


# ── ② 오프라인 셋 ──────────────────────────────────────────────

def test_the_glyphs_live_in_the_repo():
    """지도 글자가 저장소 안에 있다. **이것이 W13-4 의 증표다.**"""
    d = ROOT / "web" / "fonts"
    pbf = sorted(d.rglob("*.pbf"))
    assert pbf, "web/fonts 에 글자 파일이 없다 — 오프라인에서 도로 이름이 사라진다"
    for p in pbf:
        assert p.stat().st_size > 0, f"{p.name} 이 비었다"
    stacks = {p.parent.name for p in pbf}
    src = (NAVI / "src" / "components" / "layers.ts").read_text(encoding="utf-8")
    for s in stacks:
        assert s in src, f"글자 묶음 `{s}` 를 코드가 안 부른다 — 이름과 실물이 갈렸다"


def test_the_glyph_url_is_relative():
    """★ 절대 주소면 배포와 로컬 중 한쪽이 404 다(`../data/` 와 같은 사유)."""
    src = (NAVI / "src" / "components" / "layers.ts").read_text(encoding="utf-8")
    line = next(ln for ln in src.splitlines() if ln.startswith("export const GLYPHS"))
    assert "http" not in line, "글자 주소가 절대 URL 이다"
    assert "{fontstack}" in line and "{range}" in line, "MapLibre 글자 주소 꼴이 아니다"


def test_the_service_worker_prefers_network_for_judgment_data():
    """★ 판정 데이터를 캐시 먼저로 두면 **틀린 답**을 보여 준다.

    폭 판정이 바뀌었는데 옛것을 그리면 그것은 오프라인 지원이 아니다.
    """
    sw = (NAVI / "public" / "sw.js").read_text(encoding="utf-8")
    assert "/data/" in sw, "판정 데이터를 따로 안 가른다"
    i_data, i_shell = sw.index("isData"), sw.index("caches.open")
    assert i_data < len(sw) and i_shell < len(sw)
    assert "await fetch(req)" in sw, "망 먼저 갈래가 없다"
    assert "cache.match(req)" in sw, "캐시 되돌림이 없다"


def test_the_service_worker_is_registered():
    src = (NAVI / "src" / "main.tsx").read_text(encoding="utf-8")
    assert "serviceWorker" in src, "파일만 있고 등록을 안 한다"
    assert "catch" in src.split("serviceWorker", 1)[1], (
        "등록 실패를 안 삼킨다 — 워커가 없다고 내비가 안 뜨면 그것이 더 나쁘다")


def test_the_manifest_and_404_are_there():
    m = json.loads((NAVI / "public" / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["display"] == "standalone", "설치형으로 안 열린다"
    assert m.get("lang") == "ko"
    h = (ROOT / "web" / "404.html").read_text(encoding="utf-8")
    assert "http" not in h.split("<style>")[0] or "https://" not in h, (
        "없는 주소 화면이 외부를 부른다 — 오프라인에서 그것도 안 뜬다")
    for door in ("/fire-lane/", "/fire-lane/navi/"):
        assert door in h, f"404 화면에 `{door}` 문이 없다"


# ── ③ 번들 ─────────────────────────────────────────────────────

def test_the_bundle_is_split():
    """W13-3. 지도 엔진과 React 를 갈랐다 — 판정을 고쳐도 1MB 를 다시 안 받는다."""
    cfg = (NAVI / "vite.config.ts").read_text(encoding="utf-8")
    assert "manualChunks" in cfg, "청크를 안 가른다"
    for want in ("maplibre", "react"):
        assert f'"{want}"' in cfg, f"`{want}` 청크 선언이 없다"


def test_the_entry_ratchet_is_declared_and_wired():
    """★ **이 시험은 빌드본을 안 읽는다.**

    2026-09-30 실기. 종전에는 `dist` 를 읽어 래칫과 댔는데, `verify.sh` 의
    「내비 빌드」가 pytest **뒤(65/81)** 에 있어 pytest(4/81)는 **패치 적용 전
    빌드본**을 본다. 시험이 단계 순서에 기댄 것이고, 그렇게 붙은 빨간불은
    배치의 결함이 아니라 **관문 자신의 결함**이라 제일 찾기 어렵다(§316 ③).

    ★ 빌드본을 재는 일은 `naviweight --build` 하나가 한다. 여기가 무는 것은
      「선언이 있고 관문에 배선됐는가」 — 소스만 보면 답이 나오는 것들이다.
    """
    assert isinstance(NW.ENTRY_BYTES, int) and NW.ENTRY_BYTES > 10_000, "래칫이 바이트 수가 아니다(KB 로 되돌아갔나)"
    assert "ENTRY_BYTES" not in NW.RATCHETS, (
        "`ENTRY_BYTES` 를 래칫 규약에 태웠다 — 어디서나 잴 수 있는 수가 아니다(§313-1 ①)")
    sh = (ROOT / "tools" / "verify.sh").read_text(encoding="utf-8")
    assert "npm run -s build" in sh, "관문이 빌드본을 안 짓는다 — 새 클론이 늘 빨갛다"
    assert sh.index("npm run -s build") < sh.index("tools/naviweight.py --build"), \
        "짓기 전에 잰다 — 순서가 뒤집혔다"


# ── ④ 배선 ─────────────────────────────────────────────────────

def test_verify_runs_all_three_axes():
    sh = (ROOT / "tools" / "verify.sh").read_text(encoding="utf-8")
    for want in ("tools/naviweight.py", "tools/naviweight.py --build", "glyphs -- --check"):
        assert want in sh, f"verify.sh 가 `{want}` 를 안 부른다"


def test_the_source_axis_is_in_ci():
    yml = (ROOT / ".github" / "workflows" / "contract.yml").read_text(encoding="utf-8")
    assert "tools/naviweight.py" in yml, "바깥 의존 관문이 CI 에 없다"


def test_the_selftest_is_alive():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "naviweight.py"), "--selftest"],  # noqa: S603 — 트리 안의 도구다
                       capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


# ── ⑤ 빨강의 이름 (§313) ───────────────────────────────────────

def test_a_red_test_name_is_recorded():
    """★ 9분을 돌려 빨간불을 얻고 **무엇이 빨간지는 안 적는** 결함(§313)."""
    dms = _load("dms")
    got = dms._failed_names(
        "FAILED tests/test_a.py::test_x - AssertionError\n"
        "ERROR tests/test_b.py::test_y\n"
        "1 failed, 1957 passed in 543.05s\n")
    assert got == ["tests/test_a.py::test_x", "tests/test_b.py::test_y"]
    assert dms._failed_names("1958 passed in 500s") == [], "초록인데 이름을 만든다"
    src = (ROOT / "tools" / "dms.py").read_text(encoding="utf-8")
    assert '"red": _failed_names(txt)' in src, "봉인이 그 이름을 안 담는다"


def test_the_service_worker_never_caches_the_dev_server():
    """★ 개발 서버의 모듈은 **판이 바뀌어도 이름이 안 바뀐다**(`?v=` 의존 해시는 재최적화 때 바뀐다). 캐시 먼저로 잡으면 옛 모듈과 새 모듈이 한 화면에서 섞여
    React 가 두 벌이 되고 관제가 흰 화면이 된다(`Invalid hook call` · DECISIONS §699 · 실제 브라우저로 재현했다)."""
    sw = (NAVI / "public" / "sw.js").read_text(encoding="utf-8")
    assert "DEV_URL" in sw and "node_modules" in sw and "searchParams.has(\"v\")" in sw, "개발 서버 자원을 거르는 줄이 없다"
    assert sw.index("DEV_URL.test") < sw.index("caches.open"), "거르는 줄이 캐시를 여는 줄보다 뒤에 있다 — 이미 잡은 뒤다"
    assert 'const V = "fl-v1"' not in sw, "캐시 이름을 안 올렸다 — 옛 개발 모듈을 쥔 캐시가 활성화 때 안 지워진다"


def test_dev_unregisters_the_service_worker_instead_of_registering_it():
    src = (NAVI / "src" / "main.tsx").read_text(encoding="utf-8")
    tail = src.split('"serviceWorker" in navigator', 1)[1]
    assert "import.meta.env.DEV" in tail and "unregister" in tail and "caches.delete" in tail, (
        "개발에서 옛 워커를 떼고 캐시를 비우지 않는다 — 옛 세션이 남긴 워커가 개발 모듈을 계속 내준다")
    assert tail.index("import.meta.env.DEV") < tail.index(".register("), "등록이 개발 분기보다 앞에 있다"


# ── ⑥ 의존성만 바뀐 변경의 허용폭 (DECISIONS §852) ─────────────────
# ★ 무는 것은 「#415 가 초록인가」가 아니라 **허용폭이 정확히 그 경우에만 열리는가**다 —
#   경계 양쪽 · 앱 코드 섞임 · base 못 구함(닫힌 쪽) · 판별이 파일 목록에서 온다는 것.

DEP = sorted(NW.DEP_ONLY_FILES)


def test_the_slack_is_measured_from_the_declared_value_and_bites_at_the_edge():
    d = NW.ENTRY_BYTES
    assert NW.entry_verdict(d + NW.DEP_ONLY_SLACK, d, DEP)[0], "허용폭 끝(+256B)을 막는다"
    ok, why = NW.entry_verdict(d + NW.DEP_ONLY_SLACK + 1, d, DEP)
    assert not ok and "허용폭" in why, "허용폭 밖(+257B)을 통과시킨다"
    assert NW.entry_verdict(d, d, None) == (True, ""), "선언 안이면 판별을 묻지 않는다"


def test_one_app_file_takes_the_slack_to_zero():
    ok, why = NW.entry_verdict(NW.ENTRY_BYTES + 1, NW.ENTRY_BYTES, [*DEP, "web/navi/src/App.tsx"])
    assert not ok and "web/navi/src/App.tsx" in why, "앱 코드가 섞였는데 허용폭을 준다"
    ok, _ = NW.entry_verdict(NW.ENTRY_BYTES + 1, NW.ENTRY_BYTES, ["web/navi/package-lock.json", "uv.lock"])
    assert not ok, "내비 의존성 밖의 파일이 섞였는데 허용폭을 준다"


def test_unknown_base_fails_closed():
    assert not NW.entry_verdict(NW.ENTRY_BYTES + 1, NW.ENTRY_BYTES, None)[0], "base 를 못 구했는데 허용폭을 준다"
    assert not NW.entry_verdict(NW.ENTRY_BYTES + 1, NW.ENTRY_BYTES, [])[0], "바뀐 파일이 없는데 허용폭을 준다"


def _repo(tmp_path: Path) -> Path:
    """base 커밋 하나 · 그 위에 의존성만 바꾼 커밋 하나. (base 는 `base` 가지)"""
    r = tmp_path / "r"
    (r / "web" / "navi" / "src").mkdir(parents=True)
    g = ["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q", "-b", "base", str(r)], check=True, timeout=60)
    (r / "web/navi/package-lock.json").write_text("{}\n", encoding="utf-8")
    (r / "web/navi/src/App.tsx").write_text("x\n", encoding="utf-8")
    subprocess.run([*g, "add", "-A"], check=True, timeout=60)
    subprocess.run([*g, "commit", "-qm", "base"], check=True, timeout=60)
    subprocess.run([*g, "switch", "-qc", "bump"], check=True, timeout=60)
    (r / "web/navi/package-lock.json").write_text('{"v": 2}\n', encoding="utf-8")
    subprocess.run([*g, "commit", "-qam", "bump"], check=True, timeout=60)
    return r


def _clear_ci(monkeypatch) -> None:
    for k in ("GITHUB_EVENT_PATH", "GITHUB_EVENT_NAME", "GITHUB_ACTIONS"):
        monkeypatch.delenv(k, raising=False)


def test_changed_files_reads_the_list_against_a_local_base(tmp_path: Path, monkeypatch):
    r = _repo(tmp_path)
    monkeypatch.setattr(NW, "ROOT", r)
    _clear_ci(monkeypatch)
    files, _ = NW.changed_files("base")
    assert files == ["web/navi/package-lock.json"]
    (r / "web/navi/src/App.tsx").write_text("y\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                    "commit", "-qam", "app"], check=True, timeout=60)
    files, _ = NW.changed_files("base")
    assert files == ["web/navi/package-lock.json", "web/navi/src/App.tsx"], "섞인 커밋의 앱 파일을 못 본다"


def test_changed_files_is_none_when_the_base_cannot_be_found(tmp_path: Path, monkeypatch):
    r = _repo(tmp_path)
    monkeypatch.setattr(NW, "ROOT", r)
    _clear_ci(monkeypatch)
    assert NW.changed_files("origin/없는가지")[0] is None, "없는 base 로 목록을 만든다"
    assert NW.changed_files(None)[0] is None, "PR · push 밖인데 base 를 지어낸다"


def test_changed_files_reads_the_github_event(tmp_path: Path, monkeypatch):
    r = _repo(tmp_path)
    monkeypatch.setattr(NW, "ROOT", r)
    _clear_ci(monkeypatch)
    base = subprocess.run(["git", "-C", str(r), "rev-parse", "base"], capture_output=True, text=True,
                          check=True, timeout=60).stdout.strip()
    ev = tmp_path / "event.json"
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(ev))

    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    ev.write_text(json.dumps({"pull_request": {"base": {"sha": base}}}), encoding="utf-8")
    assert NW.changed_files(None)[0] == ["web/navi/package-lock.json"], "PR 의 base.sha 를 못 읽는다"

    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    ev.write_text(json.dumps({"before": base}), encoding="utf-8")
    assert NW.changed_files(None)[0] == ["web/navi/package-lock.json"], "push 의 before 를 못 읽는다"

    ev.write_text(json.dumps({"before": "0" * 40}), encoding="utf-8")
    assert NW.changed_files(None)[0] is None, "새 가지의 첫 push(before 0)에서 base 를 지어낸다"

    ev.write_text(json.dumps({"before": "f" * 40}), encoding="utf-8")
    assert NW.changed_files(None)[0] is None, "없는 커밋을 base 로 삼아 목록을 만든다"

    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    assert NW.changed_files(None)[0] is None, "base 가 없는 이벤트에서 목록을 만든다"


def _wire(monkeypatch, over: int, files):
    monkeypatch.setattr(NW, "bare_entry_bytes", lambda: (NW.ENTRY_BYTES + over, None))
    monkeypatch.setattr(NW, "changed_files", lambda base=None: (files, "시험"))
    monkeypatch.setattr(NW, "worker_faults", lambda assets=None: [])


def test_check_passes_a_dependency_only_bump_and_says_why(monkeypatch, capsys):
    _wire(monkeypatch, 64, DEP)
    bad = NW.check(True)
    assert not [b for b in bad if "진입 청크" in b], bad
    assert "+64B" in capsys.readouterr().out, "허용폭으로 통과시키면서 얼마 넘었는지 안 찍는다"


def test_check_stays_red_when_mixed_or_unknown(monkeypatch):
    _wire(monkeypatch, 64, [*DEP, "web/navi/src/App.tsx"])
    assert any("섞였다" in b for b in NW.check(True)), "섞였는데 빨강이 아니다"
    _wire(monkeypatch, 64, None)
    assert any("못 구했다" in b for b in NW.check(True)), "base 를 못 구했는데 빨강이 아니다"
    _wire(monkeypatch, NW.DEP_ONLY_SLACK + 1, DEP)
    assert any("허용폭" in b for b in NW.check(True)), "허용폭 밖인데 빨강이 아니다"
