#!/usr/bin/env bash
set -euo pipefail

file="${1:-}"

raise_mindmap_window() {
  if command -v wmctrl >/dev/null 2>&1; then
    wmctrl -xa org-knopflerfish-framework-BundleThread.org-knopflerfish-framework-BundleThread >/dev/null 2>&1 || true
    wmctrl -xa freeplane >/dev/null 2>&1 || true
  fi
}

launch_with() {
  local cmd="$1"
  if [[ -n "${file}" ]]; then
    "${cmd}" "${file}" >/dev/null 2>&1 &
  else
    "${cmd}" >/dev/null 2>&1 &
  fi
}

if [[ -n "${file}" && ! -e "${file}" ]]; then
  echo "Mind map file not found: ${file}" >&2
  exit 1
fi

if command -v freeplane >/dev/null 2>&1; then
  launch_with freeplane
else
  echo "Freeplane not found. Install Freeplane to open .mm mind maps." >&2
  exit 1
fi

sleep 1
raise_mindmap_window
