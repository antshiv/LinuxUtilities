#!/bin/bash
# Run from an extracted CKE Voice release as your regular desktop user.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
build=0
if [[ ${1:-} == --build-tools ]]; then build=1; shift; fi
model=${1:-whisper}
case "$model" in
    whisper|parakeet|cohere|cohere-nano|cohere-2) ;;
    *) echo "Choose whisper, parakeet, cohere, cohere-nano or cohere-2." >&2; exit 2 ;;
esac
if [[ $EUID == 0 || -z ${DISPLAY:-} || ${XDG_SESSION_TYPE:-} == wayland ]]; then
    echo "Open a terminal in your X11 desktop as a regular user. Only APT needs sudo." >&2
    exit 1
fi
shopt -s nullglob
packages=(cke-voice_*_all.deb)
if [[ ${#packages[@]} != 1 ]]; then
    echo "Extract the complete archive with one cke-voice Debian package." >&2
    exit 1
fi
if [[ -f SHA256SUMS ]]; then sha256sum --check SHA256SUMS; fi
if (( ! build )); then
    echo "Installing the voice client only. Use bash start.sh --build-tools $model for local conversion with CPU PyTorch."
    exec sudo apt-get --no-remove install "./${packages[0]}"
fi
printf '\n  \033[1;36mCKE VOICE\033[0m     /     Local dictation\n\n'
printf '  1    Install Terminator, Pavucontrol and CKE Voice\n'
printf '  2    Download CKE and prepare %s on this computer\n' "$model"
printf '  3    Open the first note and enable Super+V\n\n'
echo "Allow several GB for the first CPU build. Review the APT transaction below."
sudo apt-get --no-remove install "./${packages[0]}" terminator pavucontrol build-essential python3-venv cmake libssl-dev
exec /usr/bin/cke-voice desktop --build-tools --model "$model"
