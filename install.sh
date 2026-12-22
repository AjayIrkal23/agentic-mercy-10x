#!/usr/bin/env bash
# Installs agentic-mercy into ~/.claude on Linux and macOS. No administrator rights, no questions.
#
#   ./install.sh              with a page in the browser (without a screen: like --headless)
#   ./install.sh --headless   in the terminal: servers, containers, ssh
#   ./install.sh --ci         only plans what would reach the network or the rest of the machine
#
# This file only finds a Python (3.10 or newer) for install.py. Where there is none, and always on a Mac, it brings its own:
# uv from installer/tools.lock.json, checked by its hash, then a Python that uv manages. It runs with the bash 3.2 of macOS.
# Settings for a first install, as variables: OLLAMA_HOST=http://<host>:11434 (another computer's ollama),
# AGENTIC_MERCY_PERMISSION_MODE=<mode>, CONTEXT7_API_KEY=<key>.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
lock="$here/installer/tools.lock.json"
tools="$HOME/.local/share/agentic-mercy"
if [ -n "${AGENTIC_MERCY_TOOLS_DIR:-}" ]; then tools="$AGENTIC_MERCY_TOOLS_DIR/agentic-mercy-tools"; fi # why: installer/winpath.py, named_dir
system="$(uname -s)"

stop() { printf '%s\n' "$*" >&2; exit 1; }

usable() { # a Python that is new enough
  "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1
}

find_python() {
  # On a Mac /usr/bin/python3 is 3.9 or opens a dialog, and Homebrew's goes away with its next major version.
  if [ "$system" != Darwin ]; then
    for name in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
      if command -v "$name" >/dev/null 2>&1 && usable "$name"; then command -v "$name"; return 0; fi
    done
  fi
  for name in "$tools"/python/cpython-3.14-*/bin/python3.14; do # brought by an earlier run
    if [ -x "$name" ] && usable "$name"; then printf '%s\n' "$name"; return 0; fi
  done
  return 1
}

of_uv() { # one value of uv's block in the lock file: of_uv version, of_uv files linux-x64
  awk -v first="$1" -v second="${2:-}" '
    /^  "uv": \{/ { inside = 1; next }
    inside && /^  \}/ { exit }
    !inside { next }
    second == "" && $1 == "\"" first "\":" { found = $2 }
    second != "" && $1 == "\"" first "\":" { part = 1; next }
    part && /\}/ { part = 0 }
    part && $1 == "\"" second "\":" { found = $2 }
    found != "" { gsub(/[",]/, "", found); print found; exit }' "$lock"
}

bring_python() {
  local key version name sum folder got
  case "$system-$(uname -m)" in
    Linux-x86_64) key=linux-x64 ;; Linux-aarch64 | Linux-arm64) key=linux-arm64 ;;
    Darwin-arm64) key=darwin-arm64 ;; Darwin-x86_64) key=darwin-x64 ;;
    *) stop "No Python 3.10 or newer here, and none to download for $system $(uname -m). Install one and run this again." ;;
  esac
  version="$(of_uv version)" name="$(of_uv files "$key")" sum="$(of_uv sha256 "$key")"
  [ -n "$version" ] && [ -n "$name" ] && [ "${#sum}" = 64 ] || stop "installer/tools.lock.json has no uv for $key"
  folder="$tools/uv/$version"
  if [ ! -f "$folder/.complete" ]; then
    command -v curl >/dev/null 2>&1 || stop "No Python 3.10 or newer and no curl here. Install one of them and run this again."
    printf 'No usable Python here; bringing one (uv %s, checked by its hash)\n' "$version" >&2
    rm -rf "$folder" && mkdir -p "$folder"
    curl -fsSL --proto '=https' --retry 3 -o "$folder/uv.tar.gz" "https://github.com/astral-sh/uv/releases/download/$version/$name" \
      || stop "Could not download uv; is there a network?"
    if command -v sha256sum >/dev/null 2>&1; then got="$(sha256sum "$folder/uv.tar.gz")"; else got="$(shasum -a 256 "$folder/uv.tar.gz")"; fi
    if [ "${got%% *}" != "$sum" ]; then rm -rf "$folder"; stop "The downloaded uv does not match its hash. Nothing was installed."; fi
    tar -xzf "$folder/uv.tar.gz" -C "$folder" --strip-components 1
    rm "$folder/uv.tar.gz"
    printf '%s\n' install.sh >"$folder/.complete"
  fi
  UV_PYTHON_INSTALL_DIR="$tools/python" "$folder/uv" python install --quiet --no-bin 3.14 >&2 || stop "uv could not install Python 3.14"
}

for word in "$@"; do
  case "$word" in --headless | --ci) ;; *) stop "Usage: ./install.sh [--headless | --ci]" ;; esac
done
[ -f "$lock" ] || stop "installer/tools.lock.json is not beside install.sh; run it from the cloned folder"
if ! python="$(find_python)"; then
  bring_python
  python="$(find_python)" || stop "The new Python does not start here"
fi
exec "$python" "$here/install.py" "$@"
