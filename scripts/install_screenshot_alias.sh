#!/usr/bin/env bash
# Mint and Ubuntu source ~/.bash_aliases from interactive Bash sessions.
set -euo pipefail
root="$(dirname "$(dirname "$(realpath "$0")")")"
bin="$HOME/.local/bin"
mkdir -p "$bin"
for name in i import_screenshots.sh; do
    target="$bin/$name"
    if [[ ! -e "$target" && ! -L "$target" ]]; then
        ln -s "$root/scripts/i" "$target"
    elif [[ "$(readlink -f "$target" || :)" != "$root/scripts/i" ]]; then
        echo "Keeping existing $target. Use linuxutilities i for screenshot copies."
    fi
done
aliases="$HOME/.bash_aliases"
for file in "$aliases" "$HOME/.bashrc"; do
    if [[ -f "$file" ]] && grep -Eq '^[[:space:]]*(alias[[:space:]]+i=|i[[:space:]]*\(\))' "$file"; then
        exit 0
    fi
done
if [[ "$(readlink -f "$bin/i" || :)" == "$root/scripts/i" ]]; then
    printf '%s\n' '' '# LinuxUtilities screenshot import' "alias i='\"\$HOME/.local/bin/i\"'" >> "$aliases"
fi
