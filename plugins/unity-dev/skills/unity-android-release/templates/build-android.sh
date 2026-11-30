#!/usr/bin/env bash
#
# Build a Unity project for Android, and prove the result.
#
#   build-android.sh doctor       resolve what is ACTUALLY in effect; build nothing
#   build-android.sh preflight    doctor + the release gates; exit non-zero if unshippable
#   build-android.sh test         debug-signed APK, for sideloading
#   build-android.sh release      signed AAB for the store (runs the test suite first)
#   build-android.sh release --apk --install
#
#   --version-code N   set explicitly (default: keep for test, bump for release)
#   --output PATH      where to write the artifact
#   --install          adb install afterwards
#   --no-test / --test override whether the PlayMode suite runs first
#
# A build writes Builds/build-<stamp>.result on exit — "ok|fail <exit> <artifact>". Wait on THAT
# file, never on a word in the console log: colour escapes make anchored patterns fail silently.
#
# Signing comes from <script dir>/.build-env, gitignored, never from the command line where it
# would land in shell history and the process table:
#
#     UNITY_KEYSTORE=/Users/you/keys/app.keystore
#     UNITY_KEYSTORE_PASS=...
#     UNITY_KEY_ALIAS=app
#     UNITY_KEY_ALIAS_PASS=...
#
# Pairs with Editor/BuildScript.cs from the same skill. Project-agnostic: everything is discovered
# from the project, nothing is hardcoded.
#
# Environment (optional):
#   UNITY                the Editor binary; UNITY_PATH is read when UNITY is unset. Default: the
#                        install `unity editors path <ProjectVersion.txt's version>` reports, else
#                        the Hub's /Applications/Unity/Hub/Editor/<version>
#   UNITY_TEST_TIMEOUT   seconds the PlayMode suite may run    default 1800 (0 = no limit)
#   UNITY_BUILD_TIMEOUT  seconds the build may run             default 5400 (0 = no limit)
#
# Exit: 0 done · 1 refused or failed · 2 usage or not inside a project · 124 the suite or the
# build outran its timeout and was stopped (TERM, then KILL 15 s later); nothing is packaged.
#
# WHY IT IS SHAPED LIKE THIS
#   · Unity exits 0 when it never started, so the artifact — not the exit code — is the signal.
#   · "It built" is not "it runs": the artifact is read back for signer, ABIs and merged manifest.
#   · A settings file with the right name may be dormant; `doctor` follows reference chains and
#     prints what the project actually loads.
#   · Anything unrecoverable (template package name, missing keystore, re-used versionCode, a
#     native plugin with no matching ABI, a 4 KB-aligned .so under targetSdk 35+) is a REFUSAL,
#     not a warning nobody reads.

set -euo pipefail

# ── help, before anything that needs a project ────────────────────────────────────────────────

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  sed -n '3,48p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0
fi

# ── locate the project ────────────────────────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$SCRIPT_DIR"
while [[ "$REPO" != "/" && ! -f "$REPO/ProjectSettings/ProjectVersion.txt" ]]; do
  REPO="$(dirname "$REPO")"
done
[[ -f "$REPO/ProjectSettings/ProjectVersion.txt" ]] || {
  echo "not inside a Unity project (no ProjectSettings/ProjectVersion.txt above $SCRIPT_DIR)" >&2
  exit 2
}
cd "$REPO"

PS=ProjectSettings/ProjectSettings.asset
GS=ProjectSettings/GraphicsSettings.asset
QS=ProjectSettings/QualitySettings.asset
ENV_FILE="${UNITY_BUILD_ENV:-$SCRIPT_DIR/.build-env}"
HISTORY="${UNITY_BUILD_HISTORY:-$SCRIPT_DIR/build-history.tsv}"
OUT_DIR="${UNITY_BUILD_OUT:-$REPO/Builds}"
TARGET_ABI="${UNITY_TARGET_ABI:-arm64-v8a}"
TEST_TIMEOUT="${UNITY_TEST_TIMEOUT:-1800}"
BUILD_TIMEOUT="${UNITY_BUILD_TIMEOUT:-5400}"
case "$TEST_TIMEOUT$BUILD_TIMEOUT" in
  ''|*[!0-9]*) echo "UNITY_TEST_TIMEOUT and UNITY_BUILD_TIMEOUT are whole seconds" >&2; exit 2 ;;
esac

# ── arguments ─────────────────────────────────────────────────────────────────────────────────

MODE="${1:-doctor}"; shift || true
FORMAT="aab"; VERSION_CODE=""; DO_INSTALL=0; RUN_TESTS=""; OUTPUT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --apk)          FORMAT="apk" ;;
    --aab)          FORMAT="aab" ;;
    --version-code) VERSION_CODE="${2:?--version-code needs a number}"; shift ;;
    --output)       OUTPUT="${2:?--output needs a path}"; shift ;;
    --install)      DO_INSTALL=1 ;;
    --no-test)      RUN_TESTS=0 ;;
    --test)         RUN_TESTS=1 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

case "$MODE" in
  doctor|preflight) : ;;
  test)    FORMAT="apk"; RUN_TESTS="${RUN_TESTS:-0}" ;;   # quick loop
  release) RUN_TESTS="${RUN_TESTS:-1}" ;;                 # never ship something unverified
  *) echo "usage: $0 {doctor|preflight|test|release} [options]   (--help)" >&2; exit 2 ;;
esac

# ── output helpers ────────────────────────────────────────────────────────────────────────────

if [[ -t 1 ]]; then B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[31m'; N=$'\033[0m'
else B=""; G=""; Y=""; R=""; N=""; fi
STAMP="$(date +%Y%m%d-%H%M)"
mkdir -p "$OUT_DIR"

# A machine-readable completion marker, written exactly once on exit whatever happens.
#
# Anything automating this needs to know when it finished, and grepping the console log for a word
# is a trap: colour escapes mean the line does not END with the word you can see, so an anchored
# pattern never matches and the waiter spins forever. A file either exists or it does not.
#
#   RESULT="Builds/build-<stamp>.result"
#   until [ -f "$RESULT" ]; do sleep 10; done; cat "$RESULT"
RESULT_FILE="$OUT_DIR/build-${STAMP}.result"
finish() {
  local rc=$?
  stop_run
  printf '%s\t%s\t%s\n' "$([ $rc -eq 0 ] && echo ok || echo fail)" "$rc" "${OUTPUT:-}" > "$RESULT_FILE"
}

# One Editor run in the background, so a timeout or a Ctrl-C can stop it.
RUN_PID=""
stop_run() { # TERM the run, KILL it 15 s later, reap it
  local g=0
  [[ -n "$RUN_PID" ]] || return 0
  kill -TERM "$RUN_PID" 2>/dev/null || true
  while kill -0 "$RUN_PID" 2>/dev/null && [[ "$g" -lt 15 ]]; do sleep 1; g=$((g + 1)); done
  kill -KILL "$RUN_PID" 2>/dev/null || true
  wait "$RUN_PID" 2>/dev/null || true
  RUN_PID=""
}
bounded() { # bounded <seconds, 0 = no limit> <command...>: its exit code, or 124 once stopped
  local limit="$1" start rc=0; shift
  "$@" &
  RUN_PID=$!
  start=$SECONDS
  while kill -0 "$RUN_PID" 2>/dev/null; do
    if [[ "$limit" -gt 0 && $((SECONDS - start)) -ge "$limit" ]]; then stop_run; return 124; fi
    sleep 1
  done
  wait "$RUN_PID" || rc=$?
  RUN_PID=""
  return "$rc"
}

# doctor only reads; it leaves no trace in Builds/.
if [[ "$MODE" != "doctor" ]]; then trap finish EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; fi

say()  { printf '%s▸ %s%s\n' "$B" "$*" "$N"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$N" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*"; }
info() { printf '    %s\n' "$*"; }
die()  { printf '  %s✗ %s%s\n' "$R" "$*" "$N" >&2; exit 1; }
timed_out() { printf '  %s✗ %s%s\n' "$R" "$*" "$N" >&2; exit 124; }

FAILED=0
gate() { # gate <condition-result> <message> — records a preflight failure without exiting
  if [[ "$1" == "0" ]]; then ok "$2"; else printf '  %s✗%s %s\n' "$R" "$N" "$2"; FAILED=1; fi
}

yaml() { # yaml <key> [file] — first scalar value of a top-level-ish key
  grep -m1 -E "^[[:space:]]*$1:" "${2:-$PS}" 2>/dev/null | sed 's/.*: *//' | tr -d '\r' || true
}

# >>> shared:unity_editor_detect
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
# <<< shared:unity_editor_detect

# ── toolchain ─────────────────────────────────────────────────────────────────────────────────

say "Toolchain"
UNITY_VERSION="$(sed -n 's/^m_EditorVersion: *//p' ProjectSettings/ProjectVersion.txt | tr -d '\r')"
UNITY="$(unity_editor_binary "$UNITY_VERSION")"
[[ -n "$UNITY" && -x "$UNITY" ]] || die "Unity $UNITY_VERSION not found${UNITY:+ at $UNITY} (set UNITY, or UNITY_PATH, to the Editor binary)"
ok "Unity $UNITY_VERSION"

# .../<version>/Unity.app/Contents/MacOS/Unity → .../<version>   (four levels, not three:
# the PlaybackEngines directory sits BESIDE Unity.app, not inside it)
UNITY_ROOT="$(dirname "$(dirname "$(dirname "$(dirname "$UNITY")")")")"
SDK="${ANDROID_SDK_ROOT:-$UNITY_ROOT/PlaybackEngines/AndroidPlayer/SDK}"
BUILD_TOOLS=""; AAPT=""; APKSIGNER=""; ADB=""
if [[ -d "$SDK" ]]; then
  BUILD_TOOLS="$(ls -d "$SDK"/build-tools/* 2>/dev/null | sort -V | tail -1 || true)"
  [[ -n "$BUILD_TOOLS" ]] && { AAPT="$BUILD_TOOLS/aapt"; APKSIGNER="$BUILD_TOOLS/apksigner"; }
  ADB="$SDK/platform-tools/adb"
  ok "Android SDK build-tools $(basename "${BUILD_TOOLS:-none}")"
else
  warn "no Android SDK at $SDK — the Android module may not be installed"
fi

# The bundled NDK carries llvm-readelf, which is how a native library's page alignment is read.
READELF="$(ls "$UNITY_ROOT"/PlaybackEngines/AndroidPlayer/NDK/toolchains/llvm/prebuilt/*/bin/llvm-readelf 2>/dev/null | head -1 || true)"

# ── the project lock ──────────────────────────────────────────────────────────────────────────
# A stale lockfile makes every run exit 0 immediately with a ~45-line log. It is removed only when
# no Editor has this project open and no running Editor's project is unknown.

if [[ "$MODE" != "doctor" ]]; then
  EDITORS="$(unity_editor_list)"
  if unity_editor_on "$REPO" "$EDITORS"; then
    die "an Editor has this project open (or a build is already running) — close it first"
  fi
  if [[ -f Temp/UnityLockfile ]]; then
    if awk -F'\t' 'NF && $2 == "" { f = 1 } END { exit !f }' <<<"$EDITORS"; then
      die "Temp/UnityLockfile exists and an Editor whose project cannot be read is running — close it, or delete the lockfile once nothing uses this project"
    fi
    rm -f Temp/UnityLockfile
    warn "removed a stale Temp/UnityLockfile"
  fi
fi

# ── doctor: what is ACTUALLY in effect ────────────────────────────────────────────────────────
# A settings file with a plausible name is not evidence. These follow reference chains.

say "Project"
PRODUCT="$(yaml productName)"
PACKAGE="$(awk '/^  applicationIdentifier:/{f=1;next} f&&/^    Android:/{print $2;exit} f&&/^  [a-zA-Z]/{exit}' "$PS")"
VERSION_NAME="$(yaml bundleVersion)"
CURRENT_CODE="$(yaml AndroidBundleVersionCode)"
ARCH="$(yaml AndroidTargetArchitectures)"
MIN_SDK="$(yaml AndroidMinSdkVersion)"
TARGET_SDK="$(yaml AndroidTargetSdkVersion)"
BACKEND="$(awk '/^  scriptingBackend:/{f=1;next} f&&/^    Android:/{print $2;exit} f&&/^  [a-zA-Z]/{exit}' "$PS")"

info "product      ${PRODUCT:-?}"
info "package      ${PACKAGE:-<unparsed>}"
info "version      ${VERSION_NAME:-?}  code ${CURRENT_CODE:-?}"
MIN_NOTE=""   # the clamp to 25 is known for 6000.4 only; assert no floor for other editor lines
case "$UNITY_VERSION" in 6000.4*) MIN_NOTE="  (6000.4 would not go below 25)" ;; esac
info "backend      ${BACKEND:-?}  (1 = IL2CPP)     minSdk ${MIN_SDK:-?}${MIN_NOTE}"
case "${TARGET_SDK:-0}" in
  0|"") info "targetSdk    Auto = highest installed — which may be 35+, see the page-alignment check below" ;;
  *)    info "targetSdk    $TARGET_SDK (pinned)" ;;
esac
case "${ARCH:-}" in
  2) info "architecture ARM64 only" ;;
  *) info "architecture AndroidTargetArchitectures=${ARCH:-?}  (2 = ARM64 only, which is what stores want)" ;;
esac

# `grep -c` exits 1 when the count is ZERO, so `$(grep -c ... || echo 0)` produces "0\n0" —
# which then fails every comparison against "0". Assign on failure; never append.
SCENES="$(grep -c 'enabled: 1' ProjectSettings/EditorBuildSettings.asset 2>/dev/null)" || SCENES=0
info "scenes       $SCENES enabled in Build Settings"

say "Graphics — resolved, not assumed"
RP_GUID="$(grep -m1 'm_CustomRenderPipeline:' "$GS" | sed -n 's/.*guid: \([a-f0-9]*\).*/\1/p')"
if [[ -n "$RP_GUID" ]]; then
  RP_META="$(grep -rl "^guid: $RP_GUID" --include='*.meta' Assets Packages 2>/dev/null | head -1 || true)"
  RP_ASSET="${RP_META%.meta}"
  if [[ -n "$RP_ASSET" ]]; then
    ok "render pipeline in force: $RP_ASSET"
    info "HDR=$(yaml m_SupportsHDR "$RP_ASSET")  MSAA=$(yaml m_MSAA "$RP_ASSET")  renderScale=$(yaml m_RenderScale "$RP_ASSET")"
  else
    warn "GraphicsSettings points at guid $RP_GUID but no .meta matches it"
  fi
else
  info "no custom render pipeline (built-in renderer)"
fi

# Quality levels only override the above when they name an asset of their own.
OVERRIDES="$(grep -c 'renderPipeline: {fileID: 11400000' "$QS" 2>/dev/null)" || OVERRIDES=0
LEVELS="$(grep -c '^    name:' "$QS" 2>/dev/null)" || LEVELS=0
if [[ "$OVERRIDES" == "0" ]]; then
  info "quality levels ($LEVELS) do NOT override it — any per-tier RP asset in the project is DORMANT"
else
  warn "$OVERRIDES of $LEVELS quality levels override the pipeline — check which tier the platform uses:"
  grep -n 'm_PerPlatformDefaultQuality' -A6 "$QS" | sed 's/^/      /'
fi

API_RAW="$(awk '/m_BuildTarget: AndroidPlayer/{f=1} f&&/m_APIs:/{print $2; exit}' "$PS")"
AUTO="$(awk '/m_BuildTarget: AndroidPlayer/{f=1} f&&/m_Automatic:/{print $2; exit}' "$PS")"
APIS=""
for (( i=0; i<${#API_RAW}; i+=8 )); do
  case "${API_RAW:$i:8}" in
    15000000) APIS="$APIS Vulkan" ;;
    0b000000) APIS="$APIS OpenGLES3" ;;
    08000000) APIS="$APIS OpenGLES2" ;;
    *)        APIS="$APIS ${API_RAW:$i:8}" ;;
  esac
done
info "graphics APIs:${APIS:- (auto)}  $([[ "$AUTO" == "0" ]] && echo '(pinned by hand)' || echo '(automatic)')"

say "Native plugins"
ROOTS=(Assets Packages Library/PackageCache)
while IFS= read -r p; do [[ -d "$p" ]] && ROOTS+=("$p"); done \
  < <(sed -n 's/.*"file:\([^"]*\)".*/\1/p' Packages/manifest.json 2>/dev/null || true)
FOUND_AAR=0; ABI_BAD=0; ALIGN_BAD=0
while IFS= read -r aar; do
  [[ -z "$aar" ]] && continue
  FOUND_AAR=1
  # Captured, not piped: `unzip | grep -q` under pipefail reports FAILURE on a match, because
  # grep -q exits early and unzip dies of SIGPIPE.
  LIST="$(unzip -l "$aar" 2>/dev/null || true)"
  if grep -q "jni/${TARGET_ABI}/" <<<"$LIST"; then
    ok "$(basename "$aar") carries $TARGET_ABI"
  else
    printf '  %s✗%s %s has no %s — it will build fine and crash on launch\n' "$R" "$N" "$(basename "$aar")" "$TARGET_ABI"
    ABI_BAD=1
  fi
  # Page alignment decides the highest targetSdk you may set: from Android 15, a targetSdk 35+ app
  # cannot load a 4 KB-aligned .so on a 16 KB-page device. Same unzip, so check it here.
  if [[ -n "$READELF" ]]; then
    TMP_SO="$(mktemp -d)"
    unzip -oq "$aar" "jni/${TARGET_ABI}/*" -d "$TMP_SO" >/dev/null 2>&1 || true
    while IFS= read -r so; do
      [[ -z "$so" ]] && continue
      ALIGNS="$("$READELF" -l "$so" 2>/dev/null | awk '$1=="LOAD"{print $NF}' | sort -u | tr '\n' ' ')"
      ALIGNS="${ALIGNS% }"
      case " $ALIGNS " in
        *" 0x1000 "*) printf '  %s!%s %s is 4 KB aligned (LOAD %s) — needs 0x4000 for 16 KB-page devices\n' \
                             "$Y" "$N" "$(basename "$so")" "$ALIGNS"; ALIGN_BAD=1 ;;
        *)            [[ -n "${ALIGNS// /}" ]] && info "$(basename "$so") LOAD alignment $ALIGNS" ;;
      esac
    done < <(find "$TMP_SO" -name '*.so' 2>/dev/null || true)
    rm -rf "$TMP_SO"
  fi
done < <(find "${ROOTS[@]}" -name '*.aar' 2>/dev/null | grep -v '/Temp/' | sort -u || true)
# Say the zero case out loud: a silent pass and a real pass look identical otherwise.
[[ "$FOUND_AAR" == "0" ]] && info "no native .aar plugins found (searched ${#ROOTS[@]} roots incl. file: deps)"

say "Signing"
if [[ -f "$ENV_FILE" ]]; then set -a; . "$ENV_FILE"; set +a; ok "loaded $(basename "$ENV_FILE")"; fi
KEYSTORE="${UNITY_KEYSTORE:-}"
if [[ -n "$KEYSTORE" && -f "$KEYSTORE" ]]; then ok "keystore $(basename "$KEYSTORE")"
elif [[ -n "$KEYSTORE" ]];                 then warn "keystore configured but missing: $KEYSTORE"
else                                            info "no keystore configured — builds will be DEBUG-SIGNED"; fi

if [[ "$MODE" == "doctor" ]]; then say "Done"; exit 0; fi

# ── gates ─────────────────────────────────────────────────────────────────────────────────────

say "Gates"
[[ "$ABI_BAD" == "0" ]] && ok "native ABIs match $TARGET_ABI" || { FAILED=1; }
# 16 KB pages: a 4 KB-aligned library will not load under targetSdk 35+ on such a device. That is a
# refusal for anything published (Play requires 16 KB support from targetSdk 35, and a store build
# must target Play's current level, so pinning 34 is no way out) and
# a loud warning for a sideloaded test APK, which still runs on every 4 KB-page device.
if [[ "$ALIGN_BAD" == "1" ]]; then
  case "${TARGET_SDK:-0}" in
    ""|0|3[5-9]|[4-9][0-9])
      if [[ "$MODE" == "release" || "$MODE" == "preflight" ]]; then
        gate 1 "a native library is 4 KB aligned but targetSdk is ${TARGET_SDK:-Auto} — have the library rebuilt with -Wl,-z,max-page-size=16384 or replace it (a targetSdk 34 pin is for sideloaded builds only)"
      else
        warn "4 KB-aligned native library with targetSdk ${TARGET_SDK:-Auto} — this APK dies on launch on 16 KB-page devices"
      fi ;;
    *)
      warn "a native library is 4 KB aligned; targetSdk $TARGET_SDK still loads it, but only outside Play (Play will not take this targetSdk) — the library must ship 0x4000" ;;
  esac
elif [[ -z "$READELF" ]]; then
  info "no llvm-readelf in the bundled NDK — native page alignment (16 KB rule) NOT checked"
fi
[[ "$SCENES" -gt 0 ]] && ok "$SCENES scene(s) to build" \
  || { printf '  %s✗%s no enabled scenes — BuildPipeline fails with "Result: Unknown" and no error line\n' "$R" "$N"; FAILED=1; }

if [[ "$MODE" == "release" || "$MODE" == "preflight" ]]; then
  case "$PACKAGE" in
    "")                  gate 1 "package name could not be parsed from $PS" ;;
    com.DefaultCompany.*) gate 1 "package is still Unity's template default ($PACKAGE) — store identity, LOCKED once published" ;;
    *)                   gate 0 "package $PACKAGE" ;;
  esac
  [[ -n "$KEYSTORE" && -f "$KEYSTORE" ]] && gate 0 "release keystore present" || gate 1 "release needs a keystore — see the skill's signing reference"
  if grep -q '"file:' Packages/manifest.json 2>/dev/null; then
    warn "manifest.json has a file: dependency — this build is not reproducible off this machine:"
    grep -n '"file:' Packages/manifest.json | sed 's/^/      /'
  fi
fi

if [[ "$MODE" == "preflight" ]]; then
  [[ "$FAILED" == "0" ]] && { say "Shippable"; exit 0; } || { say "NOT shippable"; exit 1; }
fi
[[ "$FAILED" == "0" ]] || die "pre-flight gates failed — nothing was built"

# ── versionCode ───────────────────────────────────────────────────────────────────────────────

if [[ -z "$VERSION_CODE" ]]; then
  if [[ "$MODE" == "release" ]]; then
    VERSION_CODE=$(( ${CURRENT_CODE:-0} + 1 ))
    ok "versionCode ${CURRENT_CODE:-0} → $VERSION_CODE (auto-bumped; --version-code overrides)"
  else
    VERSION_CODE="${CURRENT_CODE:-1}"
  fi
fi
if [[ "$MODE" == "release" && -f "$HISTORY" ]] \
   && awk -F'\t' -v c="$VERSION_CODE" '$3==c{f=1} END{exit !f}' "$HISTORY"; then
  die "versionCode $VERSION_CODE was already built — see $HISTORY. Stores reject a re-used code."
fi

# ── tests ─────────────────────────────────────────────────────────────────────────────────────

if [[ "$RUN_TESTS" == "1" ]]; then
  say "PlayMode suite"
  rm -f /tmp/unity_build_tests.xml
  TEST_EXIT=0
  bounded "$TEST_TIMEOUT" "$UNITY" -projectPath "$REPO" -runTests -testPlatform PlayMode \
           -testResults /tmp/unity_build_tests.xml -logFile /tmp/unity_build_tests.log || TEST_EXIT=$?
  if [[ "$TEST_EXIT" -eq 124 ]]; then
    rm -f /tmp/unity_build_tests.xml
    timed_out "PlayMode suite still running after ${TEST_TIMEOUT}s — stopped it; no verdict, nothing packaged (UNITY_TEST_TIMEOUT)"
  fi
  [[ -f /tmp/unity_build_tests.xml ]] \
    || die "no results file — Unity never started (log: $(wc -l < /tmp/unity_build_tests.log 2>/dev/null || echo 0) lines)"
  RESULT="$(grep -oE 'total="[0-9]+" passed="[0-9]+"[^>]*failed="[0-9]+"' /tmp/unity_build_tests.xml | head -1)"
  info "$RESULT"
  grep -q 'failed="0"' <<<"$RESULT" || die "tests failed — not packaging. See /tmp/unity_build_tests.log"
  ok "green"
fi

# ── build ─────────────────────────────────────────────────────────────────────────────────────

SLUG="$(echo "${PRODUCT:-app}" | tr 'A-Z ' 'a-z-' | tr -cd 'a-z0-9-')"
STAMP="${STAMP:?}"
[[ -z "$OUTPUT" ]] && OUTPUT="$OUT_DIR/${SLUG}-${MODE}-${VERSION_CODE}-${STAMP}.${FORMAT}"
mkdir -p "$(dirname "$OUTPUT")"
rm -f "$OUTPUT"                       # so a stale artifact cannot be mistaken for a fresh one

BUILD_LOG="$OUT_DIR/build-${STAMP}.log"
say "Building $FORMAT → $OUTPUT"
info "(several minutes; log: $BUILD_LOG)"

# macOS ships bash 3.2, where "${arr[@]}" on an EMPTY array is an unbound-variable error under
# `set -u`. Bash 4.4 fixed it; a `env bash` shebang does not guarantee it.
AAB_FLAG=(); if [[ "$FORMAT" == "aab" ]]; then AAB_FLAG=(-aab); fi
# The passwords never go on Unity's command line (the process table and the log echo it):
# BuildScript.cs reads UNITY_KEYSTORE_PASS and UNITY_KEY_ALIAS_PASS from the environment.
SIGN_ARGS=()
if [[ -n "$KEYSTORE" && -f "$KEYSTORE" ]]; then
  export UNITY_KEYSTORE_PASS UNITY_KEY_ALIAS_PASS
  SIGN_ARGS=(-keystore "$KEYSTORE" -keyalias "${UNITY_KEY_ALIAS:-}")
fi

UNITY_EXIT=0
bounded "$BUILD_TIMEOUT" "$UNITY" -quit -batchmode -nographics -projectPath "$REPO" \
         -buildTarget Android -executeMethod BuildScript.BuildAndroid \
         -logFile "$BUILD_LOG" -output "$OUTPUT" -versionCode "$VERSION_CODE" \
         ${AAB_FLAG[@]+"${AAB_FLAG[@]}"} ${SIGN_ARGS[@]+"${SIGN_ARGS[@]}"} || UNITY_EXIT=$?

grep '\[BUILD\]' "$BUILD_LOG" 2>/dev/null | sed 's/^/  /' || true

# A stopped build can leave a partial artifact behind; it is never verified or recorded.
if [[ "$UNITY_EXIT" -eq 124 ]]; then
  rm -f "$OUTPUT"
  timed_out "build still running after ${BUILD_TIMEOUT}s — stopped it and removed any partial artifact (UNITY_BUILD_TIMEOUT, log $BUILD_LOG)"
fi

# Unity's exit code cannot be trusted alone: it reports 0 when it failed to start at all.
if [[ ! -f "$OUTPUT" ]]; then
  info "--- last 25 lines of $BUILD_LOG ---"
  tail -25 "$BUILD_LOG" 2>/dev/null | sed 's/^/    /'
  die "no artifact produced (unity exit $UNITY_EXIT, log $(wc -l < "$BUILD_LOG" 2>/dev/null || echo 0) lines)"
fi

# ── verify the artifact, not the exit code ────────────────────────────────────────────────────

say "Verifying $(basename "$OUTPUT")"
ok "$(du -h "$OUTPUT" | cut -f1)"

if [[ "$FORMAT" == "apk" && -x "$AAPT" ]]; then
  BADGING="$("$AAPT" dump badging "$OUTPUT" 2>/dev/null || true)"
  info "$(grep -o "package: name='[^']*' versionCode='[^']*' versionName='[^']*'" <<<"$BADGING" || echo 'package: (unreadable)')"
  info "permissions (MERGED — this is what the store sees, not your manifest):"
  grep -o "uses-permission: name='[^']*'" <<<"$BADGING" \
    | sed "s/uses-permission: name='/      /;s/'$//" | sort -u || info "      (none)"
  ABIS="$(grep -o 'native-code: .*' <<<"$BADGING" || true)"
  info "${ABIS:-native-code: (none reported — IL2CPP produced no library)}"
  grep -q "$TARGET_ABI" <<<"$ABIS" || warn "the APK does not report $TARGET_ABI"

  if [[ -x "$APKSIGNER" ]]; then
    if "$APKSIGNER" verify --print-certs "$OUTPUT" >/tmp/unity_sig.txt 2>&1; then
      DN="$(grep -m1 'Signer #1 certificate DN' /tmp/unity_sig.txt | sed 's/.*DN: //')"
      if grep -qi 'CN=Android Debug' <<<"$DN"; then
        warn "signed with the DEBUG key ($DN) — stores will reject this"
      else ok "signed: $DN"; fi
    else warn "apksigner could not verify:"; sed 's/^/      /' /tmp/unity_sig.txt | head -5; fi
  fi
elif [[ "$FORMAT" == "aab" ]]; then
  BUNDLE="$(unzip -l "$OUTPUT" 2>/dev/null || true)"
  grep -q 'base/manifest/AndroidManifest.xml' <<<"$BUNDLE" \
    && ok "valid app bundle (base/manifest present)" || die "this does not look like an app bundle"
  warn "full AAB inspection needs bundletool; upload to an internal track to see the merged result"
fi

# ── record ────────────────────────────────────────────────────────────────────────────────────

[[ -f "$HISTORY" ]] || printf 'date\tmode\tversionCode\tversionName\tpackage\tartifact\n' > "$HISTORY"
printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$(date +%Y-%m-%dT%H:%M)" "$MODE" "$VERSION_CODE" \
       "$VERSION_NAME" "$PACKAGE" "$(basename "$OUTPUT")" >> "$HISTORY"
ok "recorded in $(basename "$HISTORY")"

if [[ "$DO_INSTALL" == "1" ]]; then
  say "Installing"
  [[ "$FORMAT" == "aab" ]] && die "an AAB cannot be installed directly — build with --apk"
  DEVICES="$("$ADB" devices 2>/dev/null || true)"
  grep -qw device <<<"$DEVICES" || die "no device attached (an 'offline' entry is a stale wireless pairing)"
  "$ADB" install -r "$OUTPUT" && ok "installed — now LAUNCH it; stripping and shader faults only appear here"
fi

say "Done"
info "$OUTPUT"
info "result marker: $RESULT_FILE"
