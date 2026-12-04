#!/bin/bash
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export LC_ALL=C
unset BASH_ENV ENV DOCKER_HOST DOCKER_CONTEXT DOCKER_API_VERSION
[[ ${EUID} == 0 && -t 0 && -t 2 ]] || { echo 'STOP: authorized root terminal required' >&2; exit 1; }
etc=/etc/carservice-test-deploy
state=/var/lib/carservice-test-deploy
stage=/root/carservice-test-preparation
gate_c=d36ab9b02f83fe3b90a9c2c2a9a02681eaf69f849d9c7c46a620f20e6e959b95
gate_d=1772d63fc79169d759fe4aea462ee3f43baeb7bab4f14786af94d724c7fc7109
deploy=1d4631aafa09859b9a558b0f89a2e077d59c6913070bdf3647b2cd89a8c672b2
gate_d_bytes=35918

[[ ! -e "$etc/actions-enabled" && ! -L "$etc/actions-enabled" ]] ||
  { echo 'STOP: server automatic gate must be absent' >&2; exit 1; }

case "${1-}" in
  status)
    [[ $# == 1 ]] || exit 1
    for name in gate-d/accepted-authority.json gate-c-operation.lock deploy.lock in-progress; do
      if [[ -e "$state/$name" || -L "$state/$name" ]]; then
        printf '%s: present\n' "$name"
      else
        printf '%s: absent\n' "$name"
      fi
    done
    /usr/bin/sha256sum -- "$etc/baseline/compose.json" "$etc/docker-compose.test.yml" "$etc/environment"
    ;;
  accept)
    [[ $# == 2 && $2 =~ ^[0-9a-f]{64}$ ]] || exit 1
    exec /usr/bin/python3 -I -B -c '
import hashlib, os, stat, sys
from pathlib import Path
directory, c_hash, d_hash, d_bytes, approval, digest = sys.argv[1:]
base = Path(directory)
for parent in (base, *base.parents):
    s = parent.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != 0 or s.st_mode & 0o022:
        sys.exit("STOP: unsafe candidate stage")
def snapshot(name, expected, length=None):
    path = base / name
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_nlink != 1 or s.st_mode & 0o022:
            sys.exit("STOP: unsafe candidate file")
        raw = f.read(65537)
    if len(raw) > 65536 or (length is not None and len(raw) != length) or hashlib.sha256(raw).hexdigest() != expected:
        sys.exit("STOP: candidate fingerprint mismatch")
    return raw
snapshot("gate-c.py", c_hash)
code = snapshot("gate-d.py", d_hash, int(d_bytes))
path = str(base / "gate-d.py")
sys.argv = [path, "accept", "--approval", approval, "--approval-sha256", digest]
exec(compile(code, path, "exec"), {"__name__":"__main__", "__file__":path})
' "$stage" "$gate_c" "$gate_d" "$gate_d_bytes" "$etc/gate-d-accept-approved.json" "$2"
    ;;
  upgrade)
    [[ $# == 3 && $2 =~ ^[0-9a-f]{40}$ && $3 =~ ^[0-9a-f]{64}$ ]] || exit 1
    printf '%s  %s\n' "$deploy" /usr/local/sbin/carservice-test-deploy | /usr/bin/sha256sum --check --status
    exec /usr/local/sbin/carservice-test-deploy --manual-14-to-15 "$2" "$3"
    ;;
  *)
    echo 'Usage: test-operator.sh status | accept APPROVAL_SHA256 | upgrade REVISION APPROVAL_SHA256' >&2
    exit 1
    ;;
esac
