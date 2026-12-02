#!/usr/bin/env bash
# relock_bot_pr.sh — **판 올림 봇 PR(judgment-closure)의 재잠금을 한 줄로.**  (DECISIONS §852)
# 부류  생산   파이프라인을 다시 돌리고 판정 지문(`data/golden`)을 다시 찍는다 — 산출물에 닿으므로 절차가 아니다  (DECISIONS §398)
#
#     bash tools/relock_bot_pr.sh            열린 judgment-closure PR 을 gh 로 찾아 재잠금한다(없으면 rc 0 · 「할 일 없음」)
#     bash tools/relock_bot_pr.sh 414        그 PR 을 재잠금한다
#     bash tools/relock_bot_pr.sh --dry-run  무엇을 칠지만 찍는다(PR 찾기 · 트리 검사는 실제로 한다 — 읽기다)
#
# ── 왜 생겼나 ──────────────────────────────────────────────────
# `judgment-closure` 그룹 PR 은 `uv.lock` 만 바꾸는데 그 잠금이 판정 지문(`golden.py` 의 `uv.lock` 칸 · §345)에 든다.
# 그래서 봇 PR 은 **판정이 한 구간도 안 움직여도** `golden check` 가 빨갛다 — 봇은 파이프라인을 못 돌린다.
# 2026-12-01 #414 를 사람이 손으로 풀었다(2b2b3bf9 · 1,287구간 동일). 친 순서가 아래 여섯 단계 그대로다.
# **증명은 그대로 두고 손만 줄인다** — `check --allow-stale` 이 L1 ~ L3 전부 같다고 말할 때만 `lock` 을 친다.
#
# ── 멈추는 자리 (자동으로 치우지 않는다) ──────────────────────
#   ① 작업 트리가 더럽다           → 아무것도 안 한다
#   ② `check --allow-stale` 실패   → **lock 을 안 친다.** 판정이 움직였다 — 측정 배치이고 봇이 정할 일이 아니다(dependabot.yml 머리)
#   ③ lock 뒤 바뀐 파일이 세 파일 밖 → 커밋하지 않는다 · 목록을 찍는다
#   ④ 커밋 · 푸시 실패
#   멈추면 어느 단계에서 왜 · 지금 가지 · 되돌리는 명령을 찍고 rc 1. 트리는 사람이 본다.
#
# 밖  **머지하지 않는다**(사람 몫). **판정이 움직인 PR 을 풀지 않는다** — 그때는 무엇이 몇 구간 움직였는지 사람이 본다.
#     **대화형 입력이 없다** — 타이머에 걸 수 있게. PR 이 둘 이상이면 고르지 않고 멈춘다.
#     「`golden.py lock` 은 사람 전용」은 이 스크립트로 **좁혀졌다** — 판정이 한 구간도 안 움직였을 때만 스크립트가 치고,
#     **스크립트를 실행하는 것은 사람이다.** 창(에이전트)은 `--dry-run` 밖으로 이것을 돌리지 않는다(§852).
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT" || exit 2

#: lock 이 바꿔도 되는 파일 — #414 재잠금(2b2b3bf9)이 커밋한 셋 그대로다.
ALLOWED=(data/golden/.code_fingerprint data/processed/_manifest.json web/data/_manifest.json)
#: 이 이름이 head 가지에 든 열린 PR 을 찾는다(`dependabot.yml` 의 그룹 이름).
GROUP=judgment-closure

DRY=0
PR=""
for a in "$@"; do
  case "$a" in
    --dry-run) DRY=1 ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    ''|*[!0-9]*) echo "✗ 모르는 인자: $a  (PR 번호 · --dry-run)"; exit 2 ;;
    *) PR="$a" ;;
  esac
done

STAGE="시작"
ORIG=$(git branch --show-current)
[ -n "$ORIG" ] || ORIG=$(git rev-parse --short HEAD)
UNDO="git switch $ORIG"

stop() {
  echo
  echo "✗ 멈췄다 — 단계: $STAGE"
  echo "  이유: $1"
  local here st
  here=$(git branch --show-current 2>/dev/null)
  echo "  지금 가지: ${here:-(분리된 HEAD $(git rev-parse --short HEAD))}"
  st=$(git status --short)
  if [ -n "$st" ]; then
    echo "  트리에 남은 것(안 치웠다):"
    printf '%s\n' "$st" | sed 's/^/    /'
  fi
  echo "  되돌리려면:"
  echo "    $UNDO"
  exit 1
}

say() { echo "▸ $*"; }
# 명령을 찍고(dry 면 거기까지) 친다.
run() {
  echo "  \$ $*"
  [ "$DRY" = 1 ] && return 0
  "$@"
}

# ── ① 작업 트리 ──────────────────────────────────────────────
STAGE="① 작업 트리 검사"
if [ -n "$(git status --porcelain --untracked-files=all)" ]; then
  echo "✗ 작업 트리가 깨끗하지 않다 — 아무것도 안 했다"
  git status --short | sed 's/^/    /'
  exit 1
fi

# ── PR 찾기 ───────────────────────────────────────────────────
STAGE="PR 찾기"
if [ -z "$PR" ]; then
  if ! found=$(gh pr list --state open --limit 100 --json number,headRefName \
                 --jq ".[] | select(.headRefName | contains(\"$GROUP\")) | .number"); then
    stop "gh 로 열린 PR 목록을 못 읽었다(인증 · 네트워크)"
  fi
  n=$(printf '%s\n' "$found" | grep -c '[0-9]' || true)
  if [ "$n" = 0 ]; then
    echo "할 일 없음 — 열린 $GROUP PR 이 없다"
    exit 0
  elif [ "$n" -gt 1 ]; then
    stop "열린 $GROUP PR 이 $n 개다($(printf '%s' "$found" | tr '\n' ' ')) — 고르지 않는다. 번호를 인자로 준다"
  fi
  PR=$(printf '%s\n' "$found" | grep '[0-9]')
fi
say "PR #$PR · 돌아올 가지 $ORIG$( [ "$DRY" = 1 ] && echo ' · --dry-run(치지 않는다)')"

# ── ②~⑥ 재잠금 ───────────────────────────────────────────────
STAGE="② PR 가지로 옮기기"
run gh pr checkout "$PR" || stop "gh pr checkout $PR 실패"
UNDO="git restore --staged --worktree -- . && git switch $ORIG && uv sync    (새로 생긴 파일이 있으면 위 목록에서 보고 사람이 지운다)"
run uv sync || stop "uv sync 실패"

STAGE="③ 재잠금이 필요한가"
if [ "$DRY" = 1 ]; then
  echo "  \$ uv run python tools/golden.py stale      (rc 0 이면 「재잠금 불필요」로 돌아간다)"
elif uv run python tools/golden.py stale; then
  say "재잠금 불필요 — 원래 가지로 돌아간다"
  git switch -q "$ORIG" && uv sync -q
  exit 0
fi

STAGE="④ 산출물을 지금 코드로"
run uv run fire-lane --from segments || stop "파이프라인(--from segments) 실패"

STAGE="⑤ 판정 대조(check --allow-stale)"
echo "  \$ uv run python tools/golden.py check --allow-stale"
if [ "$DRY" = 1 ]; then
  echo "      ★ 여기서 실패하면 lock 을 치지 않고 멈춘다"
  CHECK_OUT="(dry)"
else
  CHECK_OUT=$(uv run python tools/golden.py check --allow-stale 2>&1)
  rc=$?
  printf '%s\n' "$CHECK_OUT" | sed 's/^/    /'
  [ "$rc" = 0 ] || stop "check --allow-stale 이 rc $rc — 판정이 움직였다. lock 을 치지 않았다(무엇이 몇 구간 움직였는지 사람이 본다)"
fi

STAGE="⑥ 재잠금(lock)"
run uv run python tools/golden.py lock || stop "golden.py lock 실패"

STAGE="⑦ 바뀐 파일 범위"
echo "  허용: ${ALLOWED[*]}"
if [ "$DRY" = 0 ]; then
  changed=$(git status --porcelain --untracked-files=all | cut -c4-)
  if [ -z "$changed" ]; then
    say "lock 뒤 바뀐 파일이 없다 — 이미 잠겨 있다. 원래 가지로 돌아간다"
    git switch -q "$ORIG" && uv sync -q
    exit 0
  fi
  outside=()
  files=()
  while IFS= read -r f; do
    ok=0
    for w in "${ALLOWED[@]}"; do [ "$f" = "$w" ] && ok=1; done
    if [ "$ok" = 1 ]; then files+=("$f"); else outside+=("$f"); fi
  done <<< "$changed"
  if [ "${#outside[@]}" -gt 0 ]; then
    printf '    범위 밖: %s\n' "${outside[@]}"
    stop "lock 뒤 바뀐 파일 ${#outside[@]}개가 세 파일 밖이다 — 커밋하지 않았다"
  fi
fi

STAGE="⑧ 커밋"
segs=$(printf '%s\n' "$CHECK_OUT" | sed -n 's/^L2 OK *\([0-9,]*\)구간 전부 동일.*/\1/p' | head -1)
MSG="chore(golden): $GROUP 판 올림 뒤 재잠금 — 판정 불변(${segs:-?}구간 동일)

PR #$PR. tools/relock_bot_pr.sh 가 쳤다(DECISIONS §852) — check --allow-stale 이 통과한 뒤에만 lock 한다.

$(printf '%s\n' "$CHECK_OUT" | grep -E '^L[123] ' || true)"
if [ "$DRY" = 1 ]; then
  echo "  \$ git add -- ${ALLOWED[*]}"
  echo "  \$ git commit -m 'chore(golden): $GROUP 판 올림 뒤 재잠금 — 판정 불변(N구간 동일)' …"
else
  git add -- "${files[@]}" || stop "git add 실패"
  git commit -q -m "$MSG" || stop "git commit 실패(훅이 막았으면 위 출력에 이유가 있다)"
  UNDO="git reset --hard HEAD~1 && git switch $ORIG && uv sync    (커밋을 버린다 · 다시 밀려면 git push)"
fi

STAGE="⑨ 푸시"
run git push || stop "git push 실패 — 커밋은 남아 있다"

STAGE="⑩ 원래 가지로"
run git switch "$ORIG" || stop "git switch $ORIG 실패"
run uv sync -q || stop "uv sync 실패(원래 가지)"
if [ "$DRY" = 1 ]; then
  say "dry-run 끝 — 위 순서로 친다. 아무것도 안 바꿨다"
else
  say "끝 — PR #$PR 을 재잠금해 밀었다. 머지는 사람이 한다"
fi
