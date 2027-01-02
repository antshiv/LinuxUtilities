#!/bin/bash
# Manage trusted, prebuilt CKE ASR releases. Never download or compile a model here.
set -euo pipefail
umask 077
export LC_ALL=C
die() { printf '%s\n' "$*" >&2; exit 1; }
usage() {
    echo 'Usage: linuxutilities asr install NAME DIR | list | path NAME | verify NAME | capabilities NAME | start NAME PORT | status | stop [NAME] | restart NAME PORT | relocate NAME NEW_DIR'
}
case ${1:-} in
    ''|-h|--help) usage; exit ;;
    stop) [[ $# -le 2 ]] || die "$(usage)" ;;
    list|status) [[ $# == 1 ]] || die "$(usage)" ;;
    path|verify|capabilities) [[ $# == 2 ]] || die "$(usage)" ;;
    install-pinned) [[ $# == 4 ]] || die "$(usage)" ;;
    verify-pinned|install|relocate|start|restart) [[ $# == 3 ]] || die "$(usage)" ;;
    *) die "$(usage)" ;;
esac
name=${2:-}
if [[ -n $name || $# -gt 1 ]]; then
    [[ $name =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$ ]] || die 'Invalid package name'
fi
# systemd expands percent specifiers and backslash escapes in unit properties.
# Keep spaces but reject ambiguous inputs, even after resolving a symlink.
safe_path() {
    [[ -n $1 && $1 != *[[:cntrl:]%]* && $1 != *\\* ]] || die 'Unsafe ASR path'
}
canonical() {
    local path
    safe_path "$2"
    IFS= read -r -d '' path < <(realpath -z "$1" -- "$2") || die 'Cannot resolve ASR path'
    safe_path "$path"
    printf '%s\n' "$path"
}
home=${LINUXUTILITIES_ASR_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/linuxutilities/asr}
[[ $home == /* ]] || die 'Use an absolute ASR directory'
home=$(canonical -m "$home")
if [[ $1 == list && ! -d $home ]]; then exit 0; fi
mkdir -p -- "$home"
[[ -O $home && $(stat -c %a "$home") == 700 ]] || die 'Use a dedicated, private (0700) ASR directory'
for entry in "$home"/{packages,index,logs,lock,pins}; do
    [[ ! -L $entry ]] || die "Refusing symbolic link $entry"
done
mkdir -p "$home"/{packages,index,logs,pins}
exec 9>>"$home/lock"
case $1 in
    path|list|status) lock=-s ;;
    *) lock=-x ;;
esac
flock "$lock" -n 9 || die 'Another ASR operation is in progress'
index=$home/index/$name
unit=linuxutilities-native-asr.service
stage=
starting=no
cleanup() {
    if [[ -n $stage ]]; then rm -rf -- "$stage"; fi
    if [[ $starting == yes ]]; then stop; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

# SHA256SUMS detects corruption. It is not a signature. Only accept a trusted source.
check_tree() (
    cd -- "$1"
    if [[ -f "$home/pins/$name" ]]; then
        echo "$(<"$home/pins/$name")  SHA256SUMS" | sha256sum --strict --quiet -c -
    fi
    [[ -f SHA256SUMS && -f manifest.json && -x worker && -f worker ]] || die 'Incomplete ASR release'
    [[ -z $(find . ! -type f ! -type d -print -quit) ]] || die 'Links and special files are unsupported'
    [[ $(head -c 4 worker) == $'\x7fELF' ]] || die 'Expected a native ELF worker'
    # Reject unlisted files (including a stray shared library) and unsafe checksum paths.
    awk 'length($1)!=64 || $1~/[^0-9a-f]/ || !/^[0-9a-f]+  [A-Za-z0-9_.][A-Za-z0-9_.+\/-]*$/ || /(^|\/| )\.\.?($|\/)/ {exit 1}' SHA256SUMS || die 'Invalid checksum list'
    diff -u <(cut -c67- SHA256SUMS | sort) <(find . -type f ! -path ./SHA256SUMS -printf '%P\n' | sort) || die 'Incomplete checksum coverage'
    sha256sum --strict --quiet -c SHA256SUMS
    grep -Eq '"loopback"[[:space:]]*:[[:space:]]*true[[:space:]]*[,}]' manifest.json || die 'Require a loopback worker'
    # Capability schema names vary by family (e.g. cke.tinyasr.capabilities.v1).
    grep -Eq '"schema"[[:space:]]*:[[:space:]]*"cke[.]native[.]worker[.]v1"' manifest.json || die 'Unsupported worker manifest'
    grep -Eq '"post"[[:space:]]*:[[:space:]]*"/v1/audio/transcriptions"' manifest.json || die 'Unsupported ASR endpoint'
    if grep -Eq '"native_backend"[[:space:]]*:[[:space:]]*"avx2' manifest.json; then
        for flag in avx2 f16c fma; do
            grep -qw "$flag" /proc/cpuinfo || die "Missing CPU feature $flag, use a scalar package"
        done
    fi
)
release() {
    [[ -L $index && -d $index ]] || die "No installed ASR release: $name"
    canonical -e "$index"
}
native() ( cd -- "$dir"; exec /usr/bin/env -i PATH=/nonexistent CK_NUM_THREADS=4 ./worker "$@" )
active() {
    local rc=0
    systemctl --user is-active --quiet "$unit" || rc=$?
    case $rc in
        0) return 0 ;;
        3|4) return 1 ;;
        *) die 'Cannot query the systemd user service' ;;
    esac
}
stop() {
    if active; then
        [[ $(systemctl --user show "$unit" -p Description --value) == "LinuxUtilities ASR $home" ]] || die 'A different ASR directory owns the active worker'
        if [[ -n ${1:-} ]]; then
            [[ $(systemctl --user show "$unit" -p WorkingDirectory --value) == "$1" ]] || die 'Active package changed, refresh before stopping'
        fi
        systemctl --user stop "$unit"
    fi
}
case $1 in
    install|install-pinned)
        dest=$home/packages/$name
        [[ ! -e $dest && ! -L $dest && ! -L $index && ! -e $index ]] || die 'Package already installed'
        src=$(canonical -e "$3")
        [[ -d $src && $home/ != "$src/"* && $src != / ]] || die 'Invalid release directory'
        stage=$(mktemp -d "$home/packages/.install-XXXXXXXX")
        cp -R --reflink=auto -- "$src/." "$stage/"
        chmod 700 "$stage"
        if [[ $1 == install-pinned ]]; then
            [[ $4 =~ ^[a-f0-9]{64}$ ]] || die 'Invalid worker digest'
            echo "$4  $stage/SHA256SUMS" | sha256sum --strict --quiet -c -
        fi
        check_tree "$stage"
        if [[ $1 == install-pinned ]]; then
            # --verify can pass before a worker dlopens the generated model libraries.
            /usr/bin/python3 -I - "$stage" <<'PYTHON'
import mmap, os, pathlib, re, sys
host = tuple(map(int, os.confstr("CS_GNU_LIBC_VERSION").split()[-1].split(".")))
root = pathlib.Path(sys.argv[1])
for path in [root / "worker", *root.rglob("*.so*")]:
    if not path.is_file():
        continue
    with path.open("rb") as f:
        if f.read(4) != b"\x7fELF":
            continue
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as elf:
            for match in re.finditer(rb"GLIBC_(\d+)\.(\d+)\x00", elf):
                version = tuple(map(int, match.groups()))
                if version > host:
                    sys.exit(f"Incompatible native worker. Requires glibc {version[0]}.{version[1]}.")
PYTHON
            dir=$stage
            native --verify
            printf '%s\n' "$4" > "$home/pins/$name"
        fi
        mv -T -- "$stage" "$dest"
        stage=
        ln -s -- "$dest" "$index"
        release ;;
    list)
        shopt -s nullglob
        for link in "$home"/index/*; do
            [[ -L $link ]] || continue
            printf '%s\t%s\n' "${link##*/}" "$(realpath -e "$link" || echo MISSING)"
        done ;;
    path) release ;;
    verify-pinned)
        dir=$(release)
        [[ $3 =~ ^[a-f0-9]{64}$ ]] || die 'Invalid worker digest'
        echo "$3  $dir/SHA256SUMS" | sha256sum --strict --quiet -c -
        check_tree "$dir"
        native --verify ;;
    verify|capabilities)
        dir=$(release)
        check_tree "$dir"
        native "--$1" ;;
    relocate)
        active && die 'Stop the active worker before relocating'
        dir=$(release)
        [[ ! -L $3 ]] || die 'Destination must not be a symbolic link'
        dest=$(canonical -m "$3")
        [[ ! -e $dest && $dest != "$dir/"* && $dest != "$home/index/"* && $dest != "$home/logs/"* ]] || die 'Choose a new destination'
        parent=$(dirname -- "$dest")
        [[ -d $parent && $(stat -c %d "$parent") == "$(stat -c %d "$dir")" ]] || die 'Use an existing parent on the same filesystem'
        check_tree "$dir"
        ln -sT -- "$dest" "$index.next"
        if ! mv -T -- "$dir" "$dest"; then unlink "$index.next"; exit 1; fi
        if ! mv -Tf -- "$index.next" "$index"; then
            mv -T -- "$dest" "$dir"
            unlink "$index.next"
            die 'Failed to update ASR index, restored original location'
        fi
        release ;;
    status)
        if active; then
            systemctl --user show "$unit" -p ActiveState -p MainPID -p WorkingDirectory -p ExecMainStartTimestamp -p MemoryPeak -p TasksCurrent
        else
            echo 'ActiveState=inactive'
        fi ;;
    stop)
        if [[ -n $name ]]; then
            dir=$(release)
            stop "$dir"
        else
            stop
        fi ;;
    start|restart)
        port=$3
        [[ $port =~ ^[1-9][0-9]{3,4}$ && $port -ge 1024 && $port -le 65535 ]] || die 'Invalid port'
        if [[ $1 == start ]] && active; then die 'Stop the active worker first'; fi
        dir=$(release)
        check_tree "$dir"
        log=$home/logs/$name.log
        [[ ! -L $log && ( ! -e $log || -f $log ) ]] || die 'Invalid ASR log file'
        command -v ss >/dev/null || die 'Install iproute2 to check the loopback listener'
        command -v systemd-run >/dev/null || die 'Start requires a systemd user session'
        if [[ $1 == restart ]]; then stop; fi
        systemd-run --user --quiet --collect --unit="$unit" --service-type=exec \
            --description="LinuxUtilities ASR $home" --working-directory="$dir" \
            -p UMask=0077 -p "StandardOutput=append:$log" -p StandardError=inherit \
            -p TimeoutStopSec=10 -p LimitCORE=0 \
            /usr/bin/env -i PATH=/nonexistent CK_NUM_THREADS=4 ./worker --server --port "$port"
        starting=yes
        for ((i=0;i<300;i++)); do
            active || die "Worker exited, see $log"
            pid=$(systemctl --user show "$unit" -p MainPID --value)
            sockets=$(ss -H -ltnp "sport = :$port") || die 'Cannot inspect worker listener'
            if [[ $sockets == *"pid=$pid,"* ]]; then
                awk -v pid="$pid" -v port="$port" '
                    index($0, "pid=" pid ",") && $4 != "127.0.0.1:" port { exit 1 }
                ' <<< "$sockets" || die 'Worker opened an unexpected listener'
                starting=no
                printf 'pid=%s url=http://127.0.0.1:%s log=%s\n' "$pid" "$port" "$log"
                exit 0
            fi
            sleep 0.1
        done
        die "Worker did not listen on loopback, see $log" ;;
esac
