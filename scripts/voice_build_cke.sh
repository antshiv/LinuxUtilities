#!/bin/bash
# Build a candidate without changing the working checkout or active dictation.
set -euo pipefail
umask 077
if [[ $# = 0 ]]; then
    here=$(cd "$(dirname "$0")" && pwd)
    bash "$here/voice_build_cke.sh" local
    rev=$(git -C "$HOME/Workspace/C-Kernel-Engine" rev-parse origin/main)
    ssh -T -oBatchMode=yes ryzen bash -s ryzen "$rev" < "$here/voice_build_cke.sh"
    exec python3 "$here/voice_verify_cke.py" "$rev"
fi
repo=$HOME/Workspace/C-Kernel-Engine
base=$HOME/.local/share/voice-cke
git -C "$repo" fetch --no-recurse-submodules origin main
rev=$(git -C "$repo" rev-parse origin/main)
root=$base/$rev
[[ $1 = local || ( $1 = ryzen && $rev = "$2" ) ]] || exit 1
[[ ! -f "$root/build-ready" ]] || exit 0
mkdir -p "$root"
exec 8>"$root/build.lock"
flock -n 8 || exit 1
cd "$root"
git -C "$repo" archive "$rev" Makefile include src version/v8/scripts version/v8/src | tar -x
opts=(USE_NATIVE=1 CK_ENABLE_OPENMP=1)
if [[ $1 = ryzen ]]; then
    opts=(USE_NATIVE= USE_ONEDNN=1 DNNL_INC="$HOME/.cache/onednn-3.12.0-src/include -I$HOME/.cache/onednn-3.12.0-build/include" DNNL_LIB="$HOME/.cache/onednn-3.12.0-build/src")
fi
mkdir -p build
make -j2 "${opts[@]}" build/libckernel_engine.so build/libckernel_tokenizer.so >build.log 2>&1 || { tail -c 650 build.log; exit 1; }
link_runtime() {
    mkdir -p "$2"
    for file in "$1"/*; do
        case "${file##*/}" in *.so|*.log|cached*|last*|short*) continue;; esac
        ln -sfn "$file" "$2/"
    done
    cp build/libckernel_{engine,tokenizer}.so "$2/"
    if [[ -f "$2/model_v8.c" ]]; then
        gcc -shared -fPIC -O3 -march=native -Iinclude -Iversion/v8/src "$2/model_v8.c" version/v8/src/ckernel_model_load_v8.c -o "$2/libmodel.so" -L"$2" -lckernel_engine -lckernel_tokenizer -Wl,-rpath,'$ORIGIN' -lm -fopenmp
    else
        cp "$1/libmodel.so" "$2/"
    fi
    ldd "$2/libmodel.so" | grep libckernel
}
if [[ $1 = ryzen ]]; then
    gcc -O3 version/v8/src/ck_audio_transcribe_v8.c -ldl -lm -o parakeet-transcribe
    link_runtime /data/cke/asr-private-benchmark-20261210/parakeet-runtime parakeet
    for size in nano 2b; do link_runtime /data/cke/runs/cohere-asr-v2-kv-20261211/$size "$size"; done
else
    ln -sfn "$HOME/Workspace/C-Kernel-Engine/.venv" .venv
    for role in encoder decoder; do link_runtime "$HOME/.cache/ck-engine-v8/models/whisper-base-local/$role" "$role"; done
fi
touch build-ready
echo "$rev"
