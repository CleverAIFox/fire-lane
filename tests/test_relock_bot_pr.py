"""
test_relock_bot_pr.py — 봇 PR 재잠금 스크립트가 **멈춰야 할 자리에서 멈추는가.**  (DECISIONS §852)

── 무엇을 무나 ────────────────────────────────────────────────
이 스크립트의 값은 「재잠금을 대신 쳐 준다」가 아니라 **「판정이 움직였으면 lock 을 안 친다」**다.
그래서 시험의 중심은 초록 경로가 아니라 멈춤 넷이다 — 더러운 트리 · check 실패 · 범위 밖 파일 · PR 이 여럿.

── 어떻게 ─────────────────────────────────────────────────────
임시 저장소(+ 맨 원격)에 스크립트를 복사하고, `gh` · `uv` 를 **가짜로** PATH 앞에 둔다. 가짜는 받은 인자를 장부에 적고
환경변수가 시키는 대로 rc 를 낸다. **진짜 `golden.py lock` 은 한 번도 불리지 않는다** — 그 명령은 사람 전용이고(§852 가 좁혔다)
이 시험은 그것을 부르는 순서와 조건만 본다.

IN    tools/relock_bot_pr.sh
OUT   없음(임시 폴더)
밖    **진짜 파이프라인 · 진짜 gh 를 안 부른다.** 실제 PR 에서 도는가는 사람이 처음 칠 때 본다(§852 「재지 않은 것」).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/relock_bot_pr.sh"
BOT = "dependabot/uv/part/infra/judgment-closure-abc"
ALLOWED = ("data/golden/.code_fingerprint", "data/processed/_manifest.json", "web/data/_manifest.json")

pytestmark = pytest.mark.skipif(shutil.which("bash") is None or shutil.which("git") is None, reason="환경skip(도구) — bash · git 이 없다")

FAKE_GH = r"""#!/usr/bin/env bash
echo "gh $*" >> "$FAKE_LOG"
case "$1 $2" in
  "pr list") [ -n "${FAKE_PRS:-}" ] && printf '%s\n' $FAKE_PRS; exit 0 ;;
  "pr checkout") git switch -q "$FAKE_BOT" ;;
esac
"""

FAKE_UV = r"""#!/usr/bin/env bash
echo "uv $*" >> "$FAKE_LOG"
case "$*" in
  *"golden.py stale"*) exit "${FAKE_STALE:-1}" ;;
  *"golden.py check"*)
    echo "L1 OK  구간 12 · ok 12"; echo "L2 OK  12구간 전부 동일"; echo "L3 OK  기하 동일"
    exit "${FAKE_CHECK:-0}" ;;
  *"golden.py lock"*)
    echo "new" >> data/golden/.code_fingerprint
    [ -n "${FAKE_LOCK_EXTRA:-}" ] && echo "x" >> "$FAKE_LOCK_EXTRA"
    exit 0 ;;
esac
exit 0
"""


def _git(r: Path, *a: str) -> str:
    return subprocess.run(["git", "-C", str(r), *a], check=True, timeout=60, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "part/infra", str(remote)], check=True, timeout=60)
    r = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "part/infra", str(r)], check=True, timeout=60)
    for k, v in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false"), ("core.hooksPath", "/dev/null")):
        _git(r, "config", k, v)
    (r / "tools").mkdir()
    shutil.copy2(SCRIPT, r / "tools" / "relock_bot_pr.sh")
    for p in ALLOWED:
        (r / p).parent.mkdir(parents=True, exist_ok=True)
        (r / p).write_text("old\n", encoding="utf-8")
    (r / "uv.lock").write_text("a\n", encoding="utf-8")
    _git(r, "add", "-A")
    _git(r, "commit", "-qm", "base")
    _git(r, "remote", "add", "origin", str(remote))
    _git(r, "push", "-q", "-u", "origin", "part/infra")
    _git(r, "switch", "-qc", BOT)
    (r / "uv.lock").write_text("b\n", encoding="utf-8")
    _git(r, "commit", "-qam", "deps: bump")
    _git(r, "push", "-q", "-u", "origin", BOT)
    _git(r, "switch", "-q", "part/infra")

    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, body in (("gh", FAKE_GH), ("uv", FAKE_UV)):
        (bin_ / name).write_text(body, encoding="utf-8")
        (bin_ / name).chmod(0o755)
    log = tmp_path / "log"
    log.touch()
    env = {**os.environ, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "FAKE_LOG": str(log), "FAKE_BOT": BOT,
           "FAKE_PRS": "414"}
    return r, env, log


def _run(r: Path, env: dict, *args: str, **over: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(r / "tools" / "relock_bot_pr.sh"), *args], cwd=r, env={**env, **over},
                          capture_output=True, text=True, timeout=60)


def _lock_called(log: Path) -> bool:
    return "golden.py lock" in log.read_text(encoding="utf-8")


# ── 멈춤 ───────────────────────────────────────────────────────

def test_a_failed_check_never_reaches_lock(repo):
    """★ 이 스크립트의 핵심. 판정이 움직였으면 lock 을 안 친다."""
    r, env, log = repo
    p = _run(r, env, FAKE_CHECK="1")
    assert p.returncode == 1, p.stdout
    assert not _lock_called(log), "check 가 실패했는데 lock 을 쳤다"
    assert "⑤" in p.stdout and "lock 을 치지 않았다" in p.stdout, "어느 단계에서 왜 멈췄는지 안 찍는다"
    assert _git(r, "branch", "--show-current") == BOT, "멈춘 뒤 트리를 몰래 옮겼다(자동으로 치우지 않는다)"
    assert "되돌리려면" in p.stdout and "git switch part/infra" in p.stdout, "되돌리는 명령을 안 찍는다"


def test_a_dirty_tree_does_nothing(repo):
    r, env, log = repo
    (r / "uv.lock").write_text("dirty\n", encoding="utf-8")
    p = _run(r, env)
    assert p.returncode == 1 and "깨끗하지 않다" in p.stdout
    assert log.read_text(encoding="utf-8") == "", "더러운 트리에서 gh · uv 를 불렀다"


def test_an_untracked_file_is_dirty_too(repo):
    r, env, log = repo
    (r / "stray.txt").write_text("x\n", encoding="utf-8")
    assert _run(r, env).returncode == 1
    assert log.read_text(encoding="utf-8") == ""


def test_lock_touching_a_fourth_file_stops_before_commit(repo):
    r, env, log = repo
    head = _git(r, "rev-parse", BOT)
    p = _run(r, env, FAKE_LOCK_EXTRA="uv.lock")
    assert p.returncode == 1, p.stdout
    assert "범위 밖: uv.lock" in p.stdout, "범위 밖 파일 목록을 안 찍는다"
    assert _git(r, "rev-parse", BOT) == head, "범위 밖 파일이 있는데 커밋했다"


def test_two_open_prs_are_not_chosen_between(repo):
    r, env, log = repo
    p = _run(r, env, FAKE_PRS="414 420")
    assert p.returncode == 1 and "고르지 않는다" in p.stdout
    assert "pr checkout" not in log.read_text(encoding="utf-8")


# ── 할 일 없음 ─────────────────────────────────────────────────

def test_no_open_pr_is_rc0_one_line(repo):
    r, env, log = repo
    p = _run(r, env, FAKE_PRS="")
    assert p.returncode == 0 and p.stdout.strip() == "할 일 없음 — 열린 judgment-closure PR 이 없다"
    assert "pr checkout" not in log.read_text(encoding="utf-8")


def test_not_stale_returns_home_without_lock(repo):
    r, env, log = repo
    p = _run(r, env, FAKE_STALE="0")
    assert p.returncode == 0 and "재잠금 불필요" in p.stdout
    assert not _lock_called(log)
    assert _git(r, "branch", "--show-current") == "part/infra"


# ── 초록 경로 ──────────────────────────────────────────────────

def test_success_commits_the_three_pushes_and_returns(repo):
    r, env, log = repo
    p = _run(r, env, "414")
    assert p.returncode == 0, p.stdout + p.stderr
    calls = log.read_text(encoding="utf-8")
    assert calls.index("golden.py check --allow-stale") < calls.index("golden.py lock"), "lock 이 check 보다 먼저다"
    assert _git(r, "branch", "--show-current") == "part/infra", "원래 가지로 안 돌아왔다"
    msg = _git(r, "log", "-1", "--format=%B", BOT)
    assert "판정 불변(12구간 동일)" in msg and "PR #414" in msg, msg
    assert _git(r, "show", "--name-only", "--format=", BOT) == "data/golden/.code_fingerprint"
    assert _git(r, "rev-parse", BOT) == _git(r, "rev-parse", f"origin/{BOT}"), "안 밀었다"
    assert "merge" not in calls, "머지를 불렀다 — 머지는 사람 몫이다"


def test_dry_run_prints_the_plan_and_touches_nothing(repo):
    r, env, log = repo
    p = _run(r, env, "--dry-run")
    assert p.returncode == 0, p.stdout
    out = p.stdout
    assert out.index("golden.py check --allow-stale") < out.index("golden.py lock"), "찍는 순서가 친 순서와 다르다"
    assert "lock 을 치지 않고 멈춘다" in out
    assert "밀었다" not in out, "dry-run 이 친 것처럼 말한다"
    assert not _lock_called(log) and "pr checkout" not in log.read_text(encoding="utf-8"), "dry-run 이 실제로 쳤다"
    assert _git(r, "branch", "--show-current") == "part/infra"


def test_unknown_argument_is_refused(repo):
    r, env, _ = repo
    assert _run(r, env, "--force").returncode == 2
