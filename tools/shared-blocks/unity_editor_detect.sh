# targets: tools/unity-compile-check.sh, unity-debug/scripts/lanes.sh, unity-android-release/templates/build-android.sh, unity-ios-build/templates/ios-run.sh
# unity_editor_list: one line per running Unity Editor, "<pid><TAB><project path or empty>".
# `unity editors running --format json` names each Editor's project; its answer counts only on
# exit 0, success true and partial false. pgrep then adds every Editor the CLI did not list, so
# no CLI, a failed call or an Editor the CLI cannot see never reads as "no Editor".
# A pgrep hit counts when its executable is the Editor binary and its parent is not (an Editor's
# import workers run the same binary). Bash 3.2 and set -euo pipefail safe; always returns 0.
unity_editor_list() {
  local cli="" seen=" " pids pid ppid exe args pp
  if command -v unity >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
    cli="$(unity editors running --format json --no-banner --non-interactive 2>/dev/null)" || cli=""
    cli="$(printf '%s' "$cli" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    assert d.get("success") is True and not d["data"].get("partial")
    rows = ["%d\t%s" % (int(i["pid"]), i.get("projectPath") or "") for i in d["data"]["instances"]]
except Exception:
    sys.exit(1)
print("\n".join(rows))
' 2>/dev/null)" || cli=""
    if [ -n "$cli" ]; then
      printf '%s\n' "$cli"
      seen=" $(printf '%s\n' "$cli" | cut -f1 | tr '\n' ' ')"
    fi
  fi
  # The brackets keep the pattern from matching a shell or waiter whose own command line carries it.
  pids=" $(pgrep -f '([C]ontents/MacOS/Unity|/[E]ditor/Unity)( -|$)' 2>/dev/null | tr '\n' ' ')" || pids=" "
  for pid in $pids; do
    case "$seen" in *" $pid "*) continue ;; esac
    exe="$(ps -o comm= -p "$pid" 2>/dev/null)" || continue
    case "$exe" in */Contents/MacOS/Unity|*/Editor/Unity|Unity) ;; *) continue ;; esac
    ppid="$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')" || ppid=""
    case "$pids" in *" $ppid "*) continue ;; esac
    args="$(ps -ww -o args= -p "$pid" 2>/dev/null)" || args=""
    pp="$(printf '%s\n' "$args" | awk '{ l = tolower($0); i = index(l, " -projectpath "); if (!i) exit
      s = substr($0, i + 14); sub(/^ +/, "", s); j = index(s, " -"); if (j) s = substr(s, 1, j - 1)
      sub(/ +$/, "", s); gsub(/^"|"$/, "", s); print s }')" || pp=""
    case "$pp" in /*) ;; *) pp="" ;; esac   # a relative path is unknown: it names the Editor's cwd
    printf '%s\t%s\n' "$pid" "$pp"
  done
  return 0
}
# Each `unity` call takes about a second, so the two below take an optional [list]: a
# unity_editor_list output to reuse instead of asking again.
# unity_editor_count [list]: how many Editors run on this machine, whatever project each has open.
unity_editor_count() {
  if [ $# -ge 1 ]; then printf '%s\n' "$1"; else unity_editor_list; fi | awk 'NF { n++ } END { print n + 0 }'
}
# unity_editor_on <dir> [list]: 0 when a running Editor has <dir> open (both sides through pwd -P).
unity_editor_on() {
  local want got pid pp tab list
  tab="$(printf '\t')"
  if [ $# -ge 2 ]; then list="$2"; else list="$(unity_editor_list)"; fi
  want="$(cd "$1" 2>/dev/null && pwd -P)" || want="${1%/}"
  while IFS="$tab" read -r pid pp; do
    [ -n "$pp" ] || continue
    got="$(cd "$pp" 2>/dev/null && pwd -P)" || got="${pp%/}"
    [ "$got" = "$want" ] && return 0
  done <<EOF
$list
EOF
  return 1
}
# unity_editor_binary <version>: the Editor executable to run. $UNITY wins, then $UNITY_PATH;
# otherwise the install `unity editors path <version>` reports, then the Hub's default folder.
# Prints nothing when no candidate exists; an explicit $UNITY or $UNITY_PATH is printed as given.
unity_editor_binary() {
  local v="${1:-}" dir="" c
  if [ -n "${UNITY:-}" ]; then printf '%s\n' "$UNITY"; return 0; fi
  if [ -n "${UNITY_PATH:-}" ]; then printf '%s\n' "$UNITY_PATH"; return 0; fi
  [ -n "$v" ] || return 0
  if command -v unity >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
    dir="$(unity editors path "$v" --format json --no-banner --non-interactive 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    print(d["data"]["path"] if d.get("success") is True else "")
except Exception:
    pass
' 2>/dev/null)" || dir=""
  fi
  if [ -n "$dir" ]; then
    for c in "$dir/Unity.app/Contents/MacOS/Unity" "$dir/Contents/MacOS/Unity" "$dir/Editor/Unity"; do
      if [ -x "$c" ]; then printf '%s\n' "$c"; return 0; fi
    done
  fi
  for c in "/Applications/Unity/Hub/Editor/$v/Unity.app/Contents/MacOS/Unity" \
           "$HOME/Unity/Hub/Editor/$v/Editor/Unity"; do
    if [ -x "$c" ]; then printf '%s\n' "$c"; return 0; fi
  done
  return 0
}
