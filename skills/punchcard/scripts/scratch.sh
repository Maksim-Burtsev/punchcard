#!/usr/bin/env bash
# Scratch directories for a Punchcard review: one per review, outside the
# user's tree, removed by the review that made it or swept by a later one
# once its owner is gone.
#
#   scratch.sh sweep       <repo>
#   scratch.sh init        <repo> <base_sha> <head_sha> --pid <owner> [--target <user_target>]
#   scratch.sh seed-target <user_target> <dest_target>
#   scratch.sh cleanup     <repo> <scratch_dir>
#
# init prints the scratch directory. Pass --pid $PPID from the agent's shell
# command: that $PPID is the harness. Without --pid, init records its caller's
# $PPID (its own grandparent) — never its own $PPID, which is the one-shot
# shell of the tool call and dies as soon as the call returns.
#
# Needs only git, bash 3.2+ and the base system; macOS and Linux.
set -eu

MARKER=.punchcard-owner
MAX_AGE_MIN=1440   # 24 hours, never less: a coordinator can sleep 4 hours mid-review

die() { echo "scratch.sh: $*" >&2; exit 1; }

raw_root() { local t=${TMPDIR:-/tmp}; echo "${t%/}"; }
tmp_root() { (cd "$(raw_root)" && pwd -P); }

# The repository's absolute git common dir: the same from every worktree.
repo_id() { (cd "$1" && cd "$(git rev-parse --git-common-dir)" && pwd -P); }

# Worktrees registered in <repo> whose path lies under any of the given
# prefixes (the canonical and the as-typed spelling of one directory).
worktrees_under() {
  local repo=$1; shift
  git -C "$repo" worktree list --porcelain | sed -n 's/^worktree //p' |
  while IFS= read -r wt; do
    for p in "$@"; do
      case "$wt/" in "$p"/*) printf '%s\n' "$wt"; break ;; esac
    done
  done
}

# alive | dead | unknown. A process we may not signal still exists: alive.
pid_state() {
  case $1 in ''|*[!0-9]*) echo unknown; return ;; esac
  [ "$1" -gt 1 ] || { echo unknown; return; }
  if kill -0 "$1" 2>/dev/null || ps -p "$1" >/dev/null 2>&1; then
    echo alive
  else
    echo dead
  fi
}

cleanup() {
  local repo=$1 d=${2%/} canon
  case ${d##*/} in punchcard-*) ;; *) die "not a punchcard-* directory: $d" ;; esac
  [ ! -L "$d" ] || die "refusing a symlink: $d"
  canon=$d
  [ -d "$d" ] && canon=$(cd "$d" && pwd -P)
  # remove, never prune: prune would also drop the user's own stale entries
  worktrees_under "$repo" "$canon" "$d" | while IFS= read -r wt; do
    git -C "$repo" worktree remove --force "$wt" >/dev/null 2>&1 ||
      echo "scratch.sh: could not remove worktree $wt" >&2
  done
  rm -rf "$canon"
}

sweep() {
  local repo=$1 id d owner pid
  id=$(repo_id "$repo") || die "not a git repository: $repo"
  for d in "$(tmp_root)"/punchcard-*; do
    [ -d "$d" ] && [ ! -L "$d" ] || continue
    owner= pid=
    if [ -f "$d/$MARKER" ]; then
      owner=$(sed -n 's/^repo=//p' "$d/$MARKER" | head -n 1)
      pid=$(sed -n 's/^pid=//p' "$d/$MARKER" | head -n 1)
    fi
    if [ -n "$owner" ]; then
      [ "$owner" = "$id" ] || continue                  # another repository's review
    else
      [ -n "$(worktrees_under "$repo" "$d" "$(raw_root)/${d##*/}")" ] ||
        continue                                        # nothing of ours in it
    fi
    case $(pid_state "$pid") in
      alive) continue ;;
      dead) ;;
      unknown) [ -n "$(find "$d" -prune -mmin +$MAX_AGE_MIN)" ] || continue ;;
    esac
    if cleanup "$repo" "$d"; then echo "swept $d" >&2
    else echo "scratch.sh: could not sweep $d" >&2; fi
  done
}

# Clone only on one APFS volume: there cp -c is copy-on-write. Anywhere else
# cp -c silently falls back to a full copy, and a target/ can be gigabytes.
# Compare mount points, not st_dev: macOS reports one st_dev for / and
# /System/Volumes/Data, which are two volumes.
can_clone() {
  local mp
  [ "$(uname -s)" = Darwin ] || return 1
  mp=$(df -P "$1" | awk 'NR==2 {print $NF}')
  [ -n "$mp" ] && [ "$mp" = "$(df -P "$2" | awk 'NR==2 {print $NF}')" ] || return 1
  mount | grep -qF " on $mp (apfs"
}

# Reads <user_target>, never writes to it. Prints "cloned" or "empty".
seed_target() {
  local src dest=${2%/}
  [ ! -e "$dest" ] && [ ! -L "$dest" ] || die "already exists: $dest"
  mkdir -p "$(dirname "$dest")"
  if [ -d "$1" ] && src=$(cd "$1" && pwd -P) &&
     can_clone "$src" "$(dirname "$dest")" && cp -c -R "$src" "$dest" 2>/dev/null; then
    echo cloned
  else
    rm -rf "$dest"
    mkdir "$dest"
    echo empty
  fi
}

init() {
  local repo=$1 base=$2 head=$3 pid= target= id d t sha
  shift 3
  while [ $# -gt 0 ]; do
    case $1 in
      --pid) pid=$2; shift 2 ;;
      --target) target=$2; shift 2 ;;
      *) die "unknown option: $1" ;;
    esac
  done
  [ -n "$pid" ] || pid=$(ps -o ppid= -p "$PPID" | tr -d ' ')
  id=$(repo_id "$repo") || die "not a git repository: $repo"
  sweep "$repo"
  d=$(mktemp -d "$(tmp_root)/punchcard-XXXXXX")
  printf 'repo=%s\nstarted=%s\npid=%s\n' "$id" "$(date -u +%s)" "$pid" > "$d/$MARKER"
  for t in base head; do
    if [ $t = base ]; then sha=$base; else sha=$head; fi
    git -C "$repo" worktree add --detach "$d/$t" "$sha" >/dev/null 2>&1 ||
      { cleanup "$repo" "$d"; die "git worktree add failed for $t at $sha"; }
    [ -z "$target" ] || seed_target "$target" "$d/$t/target" >/dev/null
  done
  echo "$d"
}

[ $# -ge 1 ] || die "usage: scratch.sh sweep|init|seed-target|cleanup ..."
cmd=$1; shift
case $cmd in
  sweep)       [ $# -eq 1 ] || die "usage: sweep <repo>"; sweep "$1" ;;
  init)        [ $# -ge 3 ] || die "usage: init <repo> <base> <head> --pid <pid> [--target <dir>]"; init "$@" ;;
  seed-target) [ $# -eq 2 ] || die "usage: seed-target <user_target> <dest_target>"; seed_target "$1" "$2" ;;
  cleanup)     [ $# -eq 2 ] || die "usage: cleanup <repo> <scratch_dir>"; cleanup "$1" "$2" ;;
  *)           die "unknown command: $cmd" ;;
esac
