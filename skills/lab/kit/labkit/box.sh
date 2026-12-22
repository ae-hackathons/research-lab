#!/bin/bash
# The box a cluster job runs in: box.sh <job folder> <python or -> <read-only path>...
#
# The job runs as the researcher's own user, so the box decides what that user can reach. It is a new root holding only
# the system's programs, the job's files (/job/in) and the named paths, all read-only, plus /job/out and /tmp to write.
# There is no network, no login, no other process, no Slurm. Only the kernel's own namespaces are used, no setuid helper.
# The job can't loosen it: it runs with no capabilities, and a namespace it opens can't undo mounts made out here.
set -eu -o pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
if [ "${1:-}" != --inner ]; then
  exec unshare --user --map-root-user --mount --net --uts --pid --ipc --fork --kill-child bash "$0" --inner "$@"
fi
shift; job=$1 python=$2; shift 2
fail() { echo "lab: the sandbox could not be set up: $*" >&2; exit 97; }
trap 'fail "line $LINENO"' ERR
root=$(mktemp -d /tmp/labbox.XXXXXX)
mount -t tmpfs -o size=64m,mode=755 tmpfs "$root"
ro() { # bind $1 read-only at $2, with every mount under it; a namespace must keep the flags a mount already has
  local dst="$root$2" t o x f
  if [ -d "$1" ]; then mkdir -p "$dst"; else mkdir -p "$(dirname "$dst")"; : > "$dst"; fi
  mount --rbind "$1" "$dst"
  findmnt -Rnro TARGET,OPTIONS "$dst" | while read -r t o; do
    f=ro; for x in ${o//,/ }; do case $x in nosuid|nodev|noexec|noatime|nodiratime|relatime) f=$f,$x;; esac; done
    mount -o "remount,bind,$f" "$(printf '%b' "$t")"
  done
}
for d in /usr /bin /sbin /lib /lib64 /lib32; do
  if [ -L $d ]; then ln -s "$(readlink $d)" "$root$d"; elif [ -d $d ]; then ro $d $d; fi
done
for f in /etc/passwd /etc/group /etc/ld.so.cache /etc/ld.so.conf /etc/ld.so.conf.d /etc/localtime /etc/alternatives /etc/nsswitch.conf /etc/ssl; do
  if [ -e $f ]; then ro "$(readlink -f $f)" $f; fi
done
mkdir -p "$root"/{dev/shm,proc,tmp,job/in,job/out,old}
for d in null zero full random urandom; do : > "$root/dev/$d"; mount --bind /dev/$d "$root/dev/$d"; done
for d in /dev/nvidia*; do if [ "${LAB_GPUS:-0}" != 0 ] && [ -c "$d" ]; then : > "$root$d"; mount --bind "$d" "$root$d"; fi; done
ln -s /proc/self/fd "$root/dev/fd"
mount -t tmpfs -o size=50% tmpfs "$root/dev/shm"
mount -t tmpfs -o size=20g tmpfs "$root/tmp"; mkdir "$root/tmp/home"
mount -t proc proc "$root/proc"
hostname box 2>/dev/null || true
echo "127.0.0.1 localhost box" > "$root/etc/hosts"
for p in "$@"; do
  real=$(readlink -f "$p") || fail "no such path: $p"
  [ -e "$real" ] || fail "no such path: $p"
  case "$HOME/" in "$real"/*) fail "$p holds the whole home folder";; esac
  case "$real/" in
    "$HOME"/.cache/huggingface/hub/*|"$HOME"/.cache/uv/*|"$HOME"/.local/share/uv/*) ;;
    "$HOME"/.*) fail "$p is in a hidden folder of the home, where logins live";;
  esac
  ro "$real" "$p"
  if [ -d "$real" ]; then # files of secrets inside a checkout read as empty
    find "$root$p" -maxdepth 3 -xdev \( -name '.env' -o -name '.env.*' -o -name '.netrc' -o -name '.git-credentials' -o -path '*/.git/config' \) -type f -print0 | while IFS= read -r -d '' x; do mount --bind /dev/null "$x"; done
  fi
done
if [ "$python" != - ]; then # the interpreter a virtual environment points at
  base=$(dirname "$(dirname "$(readlink -f "$python")")")
  case $base in /usr|/) ;; *) ro "$base" "$base";; esac
fi
ro "$job/in" /job/in
mount --bind "$job/out" "$root/job/out"
extra=()
for x in ${LAB_FROM:-}; do ro "${x#*=}" "/job/from/${x%%=*}"; done # what earlier jobs left: J001=<its out folder>
if [ -n "${LAB_FROM:-}" ]; then extra+=(LAB_FROM=/job/from); fi
if [ -d "$job/data" ]; then mkdir -p "$root/job/data"; ro "$job/data" /job/data; extra+=(LAB_DATA=/job/data); fi
python3 -c "import fcntl,socket,struct; fcntl.ioctl(socket.socket(socket.AF_INET, socket.SOCK_DGRAM), 0x8914, struct.pack('16sh', b'lo', 0x41))" || true  # loopback, for several processes on one machine
mount -o remount,bind,ro "$root" # before the pivot: afterwards mount has no table to find / in
cd "$root"
pivot_root . old || fail "pivot_root"
cd /
umount -l /old || fail "the old root stays" # an empty folder is left of it
if [ "$(stat -f -c %T /)" != tmpfs ] || [ -n "$(ls -A /old)" ]; then fail "still outside"; fi # the job starts in the new root or not at all
cd /job/out
for v in CUDA_VISIBLE_DEVICES HF_HUB_CACHE LAB_JOB LAB_GPUS LAB_CPUS LAB_HOURS OMP_NUM_THREADS; do if [ -n "${!v:-}" ]; then extra+=("$v=${!v}"); fi; done
if [ "$python" != - ]; then extra+=("LAB_PYTHON=$python"); fi
trap - ERR
exec setpriv --no-new-privs --bounding-set=-all --inh-caps=-all env -i PATH=/usr/bin:/bin HOME=/tmp/home TMPDIR=/tmp LANG=C.UTF-8 \
  PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 LAB_IN=/job/in LAB_OUT=/job/out "${extra[@]}" bash /job/in/job.sh
