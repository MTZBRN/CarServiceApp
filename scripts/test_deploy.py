#!/usr/bin/python3 -I
"""Root-owned TEST deploy entry point and explicit console-only 14-to-15 upgrade."""
import datetime as dt
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import secrets
import uuid
from contextlib import closing, contextmanager

# Installed beside the reviewed ops_storage module; never import from the release checkout.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ops_storage as storage

RELEASE_BRANCH = "main"
MIGRATIONS_PATH = "Backend/CarServiceShop/CarServiceShop/Migrations"
SESSION_BASELINE = "20261109094536_AddWorkshopSessions"
WORKSHEET_UPGRADE = "20261110110646_AddWorksheetVisitAndCompanySnapshot"
PROJECT = "carserviceapp-test"
NETWORK = PROJECT + "_workshop"
STORAGE_LAYOUT = "test-root-v1"
BASE = Path("/srv/carserviceapp-test")
DATA, UPLOADS, BACKUPS = (BASE / name for name in ("data", "uploads", "backups"))
DB = DATA / "app.db"
ETC = Path("/etc/carservice-test-deploy")
ENV_FILE = ETC / "environment"
# Reviewed migration baseline, never executed by the deployment helper.
LIVE_COMPOSE = ETC / "baseline/compose.json"
STATE = Path("/var/lib/carservice-test-deploy")
REPO = STATE / "source.git"
SERVICES = ("backend", "frontend")
SHA = re.compile(r"[0-9a-f]{40}")
PORTS = {"backend": {}, "frontend": {"8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": "5174"}]}}


class Refused(ValueError):
    """Reasons are fixed operator messages, never command output or input values."""


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def revision_from(line):
    require(re.fullmatch(r"[0-9a-f]{40}\n", line), "expected one full lowercase commit SHA")
    return line[:-1]


def trusted(path, private=False):
    storage.safe_path(path)
    for item in (path, *path.parents):
        st = item.stat()
        require(st.st_uid == 0 and not st.st_mode & 0o022, "unsafe runtime ownership or permissions")
    if private:
        require(not path.stat().st_mode & 0o077, "private file or directory required")


def capacity_requirements(pair_bytes):
    # Sum budgets when Docker, backup and scratch share a filesystem.
    gib = 1024 ** 3
    return ((BACKUPS, 2 * pair_bytes + gib),
            (Path("/var/tmp"), 2 * pair_bytes + gib), (STATE, 2 * gib))


def check_capacity(requirements):
    budgets = {}
    for path, needed in requirements:
        device = path.stat().st_dev
        total, free = budgets.get(device, (0, shutil.disk_usage(path).free))
        budgets[device] = (total + needed, min(free, shutil.disk_usage(path).free))
    require(all(free >= needed for needed, free in budgets.values()), "insufficient deployment disk reserve")


def validate_network(model, live_ipam):
    config = model["networks"]["workshop"]["ipam"]["config"]
    require(len(config) == 1 and len(live_ipam) == 1, "one TEST subnet required")
    subnet = ipaddress.ip_network(config[0]["subnet"])
    require(str(subnet) == live_ipam[0]["Subnet"] and subnet.version == 4, "live TEST subnet mismatch")
    addresses = [model["services"][s]["networks"]["workshop"]["ipv4_address"] for s in SERVICES]
    require(len(set(addresses)) == 2 and all(ipaddress.ip_address(a) in subnet
            and ipaddress.ip_address(a) not in (subnet.network_address, subnet.broadcast_address)
            and a != live_ipam[0].get("Gateway") for a in addresses), "invalid TEST service addresses")
    require(model["services"]["backend"]["environment"]["ReverseProxy__KnownProxies__0"] == addresses[1],
            "trusted proxy must be TEST frontend")


def preflight():
    """Local metadata/configuration checks; no fetch, DB reads or service mutations."""
    require(os.geteuid() == 0 and sys.version_info >= (3, 12), "requires root and Python 3.12+")
    for command in ("git", "gh", "docker", "sudo", "ssh", "tar"):
        require(shutil.which(command, path="/usr/sbin:/usr/bin:/sbin:/bin"), "required package missing")
    for p in (ETC, BASE, Path("/usr/local/sbin/carservice-test-deploy"),
              Path("/usr/local/sbin/ops_storage.py"), Path("/usr/local/sbin/carservice-test-ssh-gate")):
        trusted(p)
    for p in (STATE, STATE/"home", REPO, BACKUPS, ENV_FILE, LIVE_COMPOSE):
        trusted(p, private=True)
    for p in (STATE/"deploy.lock", STATE/"in-progress", ETC/"actions-enabled"):
        require(not p.is_symlink(), "linked runtime control file")
        if p.exists():
            trusted(p)
            require(p.is_file() and p.stat().st_nlink == 1, "unsafe runtime control file")
    require(not (STATE/"in-progress").exists(), "unfinished deployment requires local operator")
    frozen = ETC/"docker-compose.test.yml"
    trusted(frozen, private=True)
    # JSON is a YAML subset. Reject file-loading directives BEFORE Compose sees them.
    raw = json.loads(frozen.read_text())
    require(set(raw) == {"name", "services", "networks"}, "standalone JSON Compose required")
    require(set(raw["services"]) == set(SERVICES), "unexpected services")
    for service in raw["services"].values():
        require(not set(service).intersection({"build", "extends", "env_file", "label_file"}),
                "external Compose inputs forbidden")
    compose = ["docker", "compose", "--project-name", PROJECT, "--project-directory", str(ETC),
               "--env-file", str(ENV_FILE), "-f", str(frozen)]
    require("--wait" in run("docker", "compose", "up", "--help"), "Compose wait support required")
    model = json.loads(run(*compose, "config", "--format", "json", env={"APP_IMAGE_TAG":"preflight"}))
    validate_rendered_model(model, "preflight", raw)
    validate_network(model, json.loads(run("docker", "network", "inspect", "-f", "{{json .IPAM.Config}}", NETWORK)))
    current = containers()
    protect_storage()
    pair_bytes = 0
    for root in (DATA, UPLOADS):
        for p in (root, *root.rglob("*")):
            s = p.stat()
            require(s.st_uid == 1654 and s.st_gid == 1654 and not s.st_mode & 0o022,
                    "TEST storage requires service ownership without group/other write")
            if stat.S_ISREG(s.st_mode):
                pair_bytes += s.st_size
    docker_root = Path(run("docker", "info", "--format", "{{.DockerRootDir}}"))
    require(docker_root.is_absolute(), "unexpected Docker data root")
    check_capacity((*capacity_requirements(pair_bytes), (docker_root, 10 * 1024**3)))
    require(all(c["status"] == "running" for c in current.values()), "TEST baseline not running")
    for c in current.values():
        require(run("docker", "inspect", "-f", "{{.State.Health.Status}}", c["id"]) == "healthy",
                "unhealthy baseline")


def run(*args, env=None, stdin=None, timeout=120):
    # Drop caller environment, command output and exception arguments from user-facing logs.
    clean = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": str(STATE/"home"), "LC_ALL": "C",
             "GIT_TERMINAL_PROMPT":"0", **(env or {})}
    result = subprocess.run(args, env=clean, stdin=stdin or subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, check=True)
    return result.stdout.decode().strip()


def validate_rendered_model(model, tag, authored):
    # Compose omits false from a rendered bind object. Restore it only for binds
    # whose corresponding authored options explicitly require false (Gate D contract).
    sources = authored["services"]["backend"]["volumes"]
    require(len(sources) == 2 and all(v.get("type") == "bind" and
            v.get("bind", {}).get("create_host_path") is False for v in sources),
            "authored TEST binds must prohibit path creation")
    for volume in model["services"]["backend"].get("volumes", []):
        if any(v["target"] == volume["target"] for v in sources) and isinstance(volume.get("bind"), dict):
            volume["bind"].setdefault("create_host_path", False)
    validate_model(model, tag)


def validate_model(model, tag):
    require(model["name"] == PROJECT and set(model["services"]) == set(SERVICES), "unexpected TEST services")
    require(set(model["networks"]) == {"workshop"} and model["networks"]["workshop"]["name"] == NETWORK
            and not model["networks"]["workshop"].get("external"), "network is not TEST-owned")
    require(not any(model.get(k) for k in ("volumes", "configs", "secrets")), "unexpected shared resources")
    for name, s in model["services"].items():
        allowed = {"image","build","restart","expose","volumes","read_only","tmpfs","cap_drop","security_opt",
                   "mem_limit","cpus","pids_limit","networks","environment","ports","depends_on","command","entrypoint"}
        require(not set(s).difference(allowed), "unreviewed service option")
        require(s.get("command") is None and s.get("entrypoint") is None, "executable override")
        require(s["image"] == f"{PROJECT}-{name}:{tag}", "image needs TEST-specific repository and tag")
        require(set(s["networks"]) == {"workshop"}, "unexpected service network")
        require(s.get("read_only") and not s.get("privileged") and s.get("cap_drop") == ["ALL"],
                "unexpected service privileges")
        require(s.get("security_opt") in (["no-new-privileges:true"], ["no-new-privileges=true"]),
                "no-new-privileges required")
        require(all(entry.split(":")[0] == "/tmp" for entry in s.get("tmpfs",[])), "unexpected tmpfs target")
        mounts = s.get("volumes", [])
        expected = {"/app/data": str(DATA), "/app/uploads": str(UPLOADS)} if name == "backend" else {}
        require(len(mounts) == len(expected) and all(m["type"] == "bind" and expected.get(m["target"]) == m["source"]
                and m.get("bind", {}).get("create_host_path") is False for m in mounts), "unexpected TEST mounts")
        ports = s.get("ports", [])
        if name == "frontend":
            require(len(ports) == 1 and ports[0]["host_ip"] == "127.0.0.1" and str(ports[0]["published"]) == "5174"
                    and ports[0]["target"] == 8080 and ports[0].get("protocol","tcp") == "tcp", "unexpected frontend port")
        else:
            env = s["environment"]
            require(env.get("ASPNETCORE_ENVIRONMENT") == "Production" and env.get("DOTNET_ENVIRONMENT","Production") == "Production",
                    "TEST must run the hardened application configuration")
            require(not ports and env["ConnectionStrings__DefaultConnection"] == "Data Source=/app/data/app.db"
                    and env["Uploads__Path"] == "/app/uploads", "unexpected backend storage or ports")


def containers():
    result = {}
    # Metadata only. Never retrieve another project's env, logs or mounted file contents.
    fields = [".Id", '(index .Config.Labels "com.docker.compose.project")',
              '(index .Config.Labels "com.docker.compose.service")', ".Mounts", ".NetworkSettings.Networks", ".HostConfig.PortBindings",
              ".Image", ".State.Status"]
    template = "[" + ",".join("{{json " + field + "}}" for field in fields) + "]"
    for cid in run("docker","ps","-aq","--no-trunc").splitlines():
        ident, project, name, mounts, nets, ports, image, status = json.loads(run("docker","inspect","-f",template,cid))
        if project != PROJECT:
            for m in mounts:
                sources = [m.get("Source")]
                if m.get("Type") == "volume":
                    device = run("docker","volume","inspect","-f",'{{with .Options}}{{index . "device"}}{{end}}',m["Name"])
                    if device.startswith("/"):
                        sources.append(device)
                for source in filter(None,sources):
                    require(not any(storage.overlaps(Path(source), p) for p in (DATA,UPLOADS,BACKUPS)),
                            "another container shares TEST storage")
            require(NETWORK not in nets, "another project uses TEST network")
            continue
        require(name in SERVICES and name not in result and ident == cid, "unexpected TEST container")
        require(set(nets) == {NETWORK} and (ports or {}) == PORTS[name], "live TEST network/port mismatch")
        expected = {("/app/data", str(DATA)), ("/app/uploads", str(UPLOADS))} if name == "backend" else set()
        persistent = [m for m in mounts if not (m["Type"] == "tmpfs" and m["Destination"] == "/tmp")]
        require(len(persistent) == len(expected) and all(m["Type"] == "bind" and (m["Destination"], m["Source"]) in expected
                for m in persistent), "live TEST mount mismatch")
        result[name] = {"id":cid,"image":image,"status":status}
    require(set(result) == set(SERVICES), "expected an existing TEST installation with two services")
    owner = run("docker","network","inspect","-f",'{{index .Labels "com.docker.compose.project"}}',NETWORK)
    require(owner == PROJECT, "live network ownership mismatch")
    return result


def migration_state(db=None):
    with closing(storage.readonly(DB if db is None else db)) as con:
        # EF inserts history entries in application order; sorting by ID would hide reordering.
        return [row[0] for row in con.execute('SELECT MigrationId FROM __EFMigrationsHistory ORDER BY rowid')]


def verify_migration_history(expected):
    actual = migration_state()
    require(actual == expected, "database history differs from TEST policy")
    return actual


def check_ci(sha):
    token = ETC / "actions-read.token"
    trusted(token, private=True)
    auth = {"GH_TOKEN": token.read_text().strip()}
    branch = json.loads(run("gh", "api", "--hostname", "github.com",
                            "repos/MTZBRN/CarServiceApp/branches/main", env=auth))
    require(branch.get("protected") is True and branch["commit"]["sha"] == sha,
            "revision is not the protected main tip")
    endpoint = ("repos/MTZBRN/CarServiceApp/actions/workflows/worksheet-ci.yml/runs"
                f"?branch={RELEASE_BRANCH}&event=push&head_sha={sha}&per_page=1")
    runs = json.loads(run("gh","api","--hostname","github.com",endpoint,
                          env=auth))["workflow_runs"]
    require(runs and all(runs[0].get(k) == v for k,v in {
        "head_sha":sha, "head_branch":RELEASE_BRANCH, "event":"push", "status":"completed",
        "conclusion":"success",
    }.items()), "no successful main CI for this exact revision")


def check_activation():
    marker = ETC / "actions-enabled"
    require(marker.is_file() and marker.stat().st_nlink == 1, "TEST deployment is disabled")
    trusted(marker)


def read_continuous_policy(path):
    trusted(path, private=True)
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 65536,
            "unsafe TEST continuous policy")
    policy = json.loads(path.read_text())
    digests = ("frozen_compose_sha256", "compose_sha256", "env_sha256", "gate_d_acceptance_sha256")
    require(isinstance(policy, dict) and set(policy) == {
        "mode", "branch", "storage_layout", "migrations_tree", "migrations", *digests,
    } and policy["mode"] in ("continuous-test-v1", "test-nullable-columns-v1") and policy["branch"] == RELEASE_BRANCH
        and policy["storage_layout"] == STORAGE_LAYOUT, "invalid TEST continuous policy")
    require(isinstance(policy["migrations_tree"], str) and SHA.fullmatch(policy["migrations_tree"])
            and all(isinstance(policy[key], str) and re.fullmatch(r"[0-9a-f]{64}", policy[key])
                    for key in digests), "invalid TEST policy fingerprints")
    migrations = policy["migrations"]
    require(isinstance(migrations, list) and migrations
            and all(isinstance(item, str) and item for item in migrations)
            and migrations == sorted(set(migrations)), "invalid migration inventory")
    return policy


def check_gate_d_acceptance(policy):
    marker = STATE / "gate-d" / "accepted-authority.json"
    require(marker.is_file(), "Gate D acceptance required")
    trusted(marker, private=True)
    info = marker.stat()
    require(info.st_nlink == 1 and 0 < info.st_size <= 65536
            and storage.digest(marker) == policy["gate_d_acceptance_sha256"],
            "Gate D acceptance fingerprint mismatch")


def check_migration_inventory(git, tree, expected):
    files = run(*git, "ls-tree", "--name-only", tree).splitlines()
    entries = [name.removesuffix(".cs") for name in files
               if re.fullmatch(r"[0-9]{14}_[A-Za-z0-9_]+\.cs", name)]
    designers = {name.removesuffix(".Designer.cs") for name in files
                 if re.fullmatch(r"[0-9]{14}_[A-Za-z0-9_]+\.Designer\.cs", name)}
    require(sorted(entries) == expected and set(entries) == designers,
            "release migration inventory differs from accepted TEST")


def check_release(git, sha, policy_path, policy, frozen):
    check_activation()
    require(SHA.fullmatch(sha) and read_continuous_policy(policy_path) == policy,
            "TEST continuous policy changed")
    check_gate_d_acceptance(policy)
    validate_configuration_approval(policy, frozen)
    return check_source(git, sha, policy)


def check_source(git, sha, policy):
    ref = "refs/heads/" + RELEASE_BRANCH
    tracking = "refs/remotes/origin/" + RELEASE_BRANCH
    run(*git,"fetch","--no-tags","origin",f"+{ref}:{tracking}")
    require(run(*git,"rev-parse","--verify",tracking) == sha, "revision is not the current main tip")
    require(run(*git,"cat-file","-t",sha) == "commit", "expected commit")
    tree = run(*git, "rev-parse", "--verify", f"{sha}:{MIGRATIONS_PATH}")
    if policy.get("mode") == "test-nullable-columns-v1":
        migrations = appended_inventory(git, tree, policy)
    else:
        require(tree == policy["migrations_tree"] and run(*git, "cat-file", "-t", tree) == "tree",
                "migration sources changed; separate TEST review required")
        migrations = policy["migrations"]
        check_migration_inventory(git, tree, migrations)
    check_ci(sha)
    return tree, migrations


def migration_blobs(git, tree):
    files = {}
    for entry in run(*git, "ls-tree", tree).splitlines():
        meta, name = entry.split("\t")
        mode, kind, oid = meta.split()
        require(mode == "100644" and kind == "blob" and SHA.fullmatch(oid),
                "unexpected migration tree entry")
        files[name] = oid
    ids = sorted(name[:-3] for name in files if re.fullmatch(r"[0-9]{14}_[A-Za-z0-9_]+\.cs", name))
    expected = {id + suffix for id in ids for suffix in (".cs", ".Designer.cs")}
    require(set(files) == expected | {"ApplicationDbContextModelSnapshot.cs"}, "unexpected migration inventory")
    return ids, files


def appended_inventory(git, tree, policy):
    before, old = migration_blobs(git, policy["migrations_tree"])
    target, new = migration_blobs(git, tree)
    require(before == policy["migrations"] and target[:len(before)] == before,
            "migration history is not an ordered extension")
    require(all(new[name] == oid for name, oid in old.items()
                if name != "ApplicationDbContextModelSnapshot.cs"), "historical migration source changed")
    require(before != target or tree == policy["migrations_tree"], "snapshot changed without migration")
    return target


def read_upgrade_policy(path, digest):
    require(re.fullmatch(r"[0-9a-f]{64}", digest), "manual upgrade approval digest required")
    trusted(path, private=True)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                info.st_uid == info.st_gid == 0 and stat.S_IMODE(info.st_mode) == 0o600
                and 0 < info.st_size <= 65536, "unsafe manual upgrade approval")
        raw = source.read(65537)
    require(len(raw) <= 65536 and hashlib.sha256(raw).hexdigest() == digest,
            "manual upgrade approval changed")
    return validate_upgrade_policy(json.loads(raw))


def validate_upgrade_policy(policy):
    require(isinstance(policy, dict) and policy.get("operation") == "test-upgrade-14-to-15" and policy.get("approved") is True
            and policy.get("branch") == RELEASE_BRANCH and policy.get("storage_layout") == STORAGE_LAYOUT
            and all(policy.get(k) is True for k in ("github_gate_disabled", "ingress_closed",
                    "custody_continuous", "recovery_ready")), "manual upgrade prerequisites not approved")
    require(all(isinstance(policy.get(k), str) and policy[k].strip()
                for k in ("decision_reference", "decision_maker", "recovery_reference")),
            "manual upgrade decision or recovery reference missing")
    for key in ("gate_d_acceptance_sha256", "compose_sha256", "frozen_compose_sha256",
                "env_sha256", "recovery_sha256"):
        require(isinstance(policy.get(key), str) and re.fullmatch(r"[0-9a-f]{64}", policy[key]),
                "invalid manual upgrade fingerprint")
    require(all(isinstance(policy.get(key), str) and SHA.fullmatch(policy[key])
                for key in ("revision", "migrations_tree")), "invalid manual upgrade revision or tree")
    before, after = policy.get("before_migrations"), policy.get("migrations")
    require(isinstance(before, list) and len(before) == 14 and
            all(isinstance(item, str) and re.fullmatch(r"[0-9]{14}_[A-Za-z0-9_]+", item) for item in before)
            and before == sorted(set(before)) and before[-1] == SESSION_BASELINE
            and after == before + [WORKSHEET_UPGRADE], "manual migration history is not the reviewed 14-to-15 extension")
    ids = policy.get("current_ids")
    require(isinstance(ids, dict) and set(ids) == set(SERVICES) and
            all(isinstance(x, str) and re.fullmatch(r"[0-9a-f]{64}", x) for x in ids.values())
            and len(set(ids.values())) == 2, "manual upgrade current IDs required")
    require(type(policy.get("max_upload_bytes")) is int and policy["max_upload_bytes"] > 0,
            "manual upgrade restore bound required")
    start, end = (dt.datetime.fromisoformat(policy[key]) for key in ("window_start_utc", "window_end_utc"))
    require(start.utcoffset() == end.utcoffset() == dt.timedelta(0)
            and start <= dt.datetime.now(dt.UTC) < end, "manual upgrade is outside its approved UTC window")
    return policy


def check_upgrade_gates():
    require(not os.path.lexists(ETC / "actions-enabled"), "automatic TEST gate must stay disabled")


def check_upgrade_release(git, sha, path, digest, policy, frozen):
    check_upgrade_gates()
    require(read_upgrade_policy(path, digest) == policy and policy["revision"] == sha,
            "manual upgrade release or approval changed")
    check_gate_d_acceptance(policy)
    accepted = json.loads((STATE / "gate-d" / "accepted-authority.json").read_text())
    require(accepted.get("ids") == policy["current_ids"], "manual upgrade IDs differ from accepted Gate D")
    recovery = Path(policy["recovery_reference"])
    require(recovery.is_absolute(), "manual recovery reference must be absolute")
    trusted(recovery, private=True)
    require(recovery.is_file() and recovery.stat().st_nlink == 1
            and storage.digest(recovery) == policy["recovery_sha256"], "manual recovery reference changed")
    validate_configuration_approval(policy, frozen)
    check_source(git, sha, policy)


@contextmanager
def gate_operation_lock():
    import fcntl
    lock = STATE / "gate-c-operation.lock"
    trusted(STATE, private=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_uid == info.st_gid == 0 and stat.S_IMODE(info.st_mode) == 0o600,
                "unsafe Gate C/D operation lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def check_not_deployed(sha):
    # Run under deploy.lock. Healthy journals are the existing completion record.
    for journal in STATE.glob("*.json"):
        if re.fullmatch(r"[0-9a-f]{32}", journal.stem):
            trusted(journal, private=True)
            require(journal.is_file() and journal.stat().st_nlink == 1, "unsafe TEST journal")
            record = json.loads(journal.read_text())
            require(record.get("stage") != "healthy" or record.get("revision") != sha,
                    "revision already deployed to TEST")


def check_mount_layout():
    # Mount aliases can have innocent-looking paths; refuse host submounts and hard links.
    rows = [line.split() for line in Path("/proc/self/mountinfo").read_text().splitlines()]
    root = next(row for row in rows if row[4] == "/")
    def decoded(value):
        return Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1],8)), value))
    for row in rows:
        mount = decoded(row[4])
        require(mount == Path("/") or not any(storage.overlaps(mount,p) for p in (DATA,UPLOADS,BACKUPS)),
                "TEST storage mount needs independent isolation review")
        if mount != Path("/") and row[2] == root[2]:
            require(not any(storage.overlaps(decoded(row[3]),decoded(root[3])/p.relative_to("/"))
                            for p in (DATA,UPLOADS,BACKUPS)), "TEST storage is aliased elsewhere")
    for root in (DATA, UPLOADS):
        storage.safe_path(root)
        require(root.is_dir(), "missing TEST storage")
    storage.safe_path(DB)
    require(DB.is_file() and DB.stat().st_nlink == 1, "existing isolated TEST database required")


def protect_storage():
    check_mount_layout()
    for root in (DATA, UPLOADS):
        for p in root.rglob("*"):
            require(not p.is_symlink() and (p.is_dir() or (p.is_file() and p.stat().st_nlink == 1)),
                    "unsafe TEST storage entry")


def adopt_backup_sidecars(absent):
    # A root SQLite reader can create WAL/SHM even in read-only mode. Leave
    # existing sidecars alone and admit only new regular files from this read.
    for path in absent:
        if not os.path.lexists(path):
            continue
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                    and (info.st_uid, info.st_gid) in ((0, 0), (1654, 1654)),
                    "unexpected TEST backup sidecar")
            require(path.name.endswith("-shm") or info.st_size == 0, "unexpected nonempty new TEST WAL")
            os.fchown(fd, 1654, 1654)
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)


def verify_backup(backup, before, max_upload_bytes=None):
    with tempfile.TemporaryDirectory(prefix="carservice-test-verify-",
                                     dir="/var/tmp" if os.name == "posix" else None) as tmp:
        scratch = Path(tmp)/"carserviceapp-restore-test-pair"
        if max_upload_bytes is None:
            storage.restore_test(backup, scratch)
        else:
            storage.restore_test(backup, scratch, max_upload_bytes=max_upload_bytes)
            require(migration_state(scratch/"data/app.db") == before,
                    "restored before-upgrade migration history mismatch")


def persist_policy(path, policy):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as draft:
        json.dump(policy, draft, sort_keys=True)
        draft.write("\n")
        draft.flush()
        os.fsync(draft.fileno())
    os.replace(draft.name, path)
    directory = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def isolated_container():
    return ["docker", "run", "--pull", "never", "--network", "none", "--read-only",
            "--tmpfs", "/tmp", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", "1654:1654", "--pids-limit", "256", "--memory", "512m"]


def release_schema(image, baseline, target):
    plan = json.loads(run(*isolated_container(), "--rm", image,
                          "--describe-test-migrations", baseline))
    require(plan["migrations"] == target and plan["schema"], "compiled migration inventory mismatch")
    return plan["schema"]


def validate_result(db, uploads, backup, target, schema):
    require(migration_state(db) == target, "unexpected resulting migration history")
    storage.database_info(db)  # integrity_check and foreign_key_check
    require(storage.inventory(uploads) == json.loads((backup/"manifest.json").read_text())["uploads"],
            "upload inventory changed")
    with closing(storage.readonly(backup/"database.sqlite")) as old, closing(storage.readonly(db)) as new:
        actual = new.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "
                             "WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name")
        require(list(map(list, actual)) == schema, "result differs from fresh release schema")
        for (table,) in old.execute("SELECT name FROM sqlite_schema WHERE type='table'"):
            def identifier(name):
                return '"' + name.replace('"', '""') + '"'
            cols = [identifier(row[1]) for row in old.execute("SELECT * FROM pragma_table_xinfo(?)", (table,))]
            query = "SELECT " + ",".join(cols) + " FROM " + identifier(table)
            params = ()
            if table == "__EFMigrationsHistory":
                query += " WHERE MigrationId <= ?"
                params = (old.execute("SELECT MAX(MigrationId) FROM __EFMigrationsHistory").fetchone()[0],)
            query += " ORDER BY rowid"
            prior = old.execute(query, params)
            current = new.execute(query, params)
            while True:
                batch = prior.fetchmany(128)
                require(batch == current.fetchmany(128), "pre-existing database records changed")
                if not batch:
                    break


def rehearse_backup(backup, before, target, schema, image):
    with tempfile.TemporaryDirectory(prefix="carservice-test-verify-", dir="/var/tmp") as tmp:
        scratch = Path(tmp)/"carserviceapp-restore-test-pair"
        storage.restore_test(backup, scratch)
        db = scratch/"data/app.db"
        require(migration_state(db) == before, "restored migration history differs")
        mounts = []
        for name in ("data", "uploads"):
            directory = scratch/name
            for path in (directory, *directory.rglob("*")):
                os.chown(path, 1654, 1654)
            mounts.extend(["--mount", f"type=bind,src={directory},dst=/app/{name}"])
        cid = run(*isolated_container(), "-d", *mounts, "-e", "Jwt__Key=" + secrets.token_hex(48),
                  "-e", "Jwt__Issuer=urn:carservice:test-rehearsal",
                  "-e", "Jwt__Audience=urn:carservice:test-client",
                  "--health-interval=2s", "--health-retries=30", image)
        require(re.fullmatch(r"[a-f0-9]{64}", cid), "invalid rehearsal container")
        try:
            for _ in range(90):
                status = run("docker", "inspect", "-f", "{{.State.Status}}:{{.State.Health.Status}}", cid)
                if status == "running:healthy":
                    break
                require(status == "running:starting", "restored backend startup failed")
                time.sleep(2)
            else:
                raise Refused("restored backend health timeout")
            run("docker", "stop", "--time", "45", cid)
        finally:
            run("docker", "rm", "-fv", cid)
        validate_result(db, scratch/"uploads", backup, target, schema)


def smoke():
    for path, expected in (("/",200),("/api/Auth/me",401)):
        with closing(http.client.HTTPConnection("127.0.0.1",5174,timeout=10)) as conn:
            conn.request("GET",path)
            response = conn.getresponse()
            require(response.status == expected, "TEST smoke status failed")
            if path == "/":
                require(b'id="root"' in response.read(65536), "TEST SPA missing")


def validate_configuration_approval(policy, frozen):
    require(policy.get("storage_layout") == STORAGE_LAYOUT, "storage layout approval required")
    for path in (LIVE_COMPOSE, frozen, ENV_FILE):
        trusted(path, private=True)
    # All three inputs are root-controlled. Never read the legacy worktree.
    require(storage.digest(frozen) == policy["frozen_compose_sha256"]
            and storage.digest(storage.safe_path(LIVE_COMPOSE)) == policy["compose_sha256"]
            and storage.digest(ENV_FILE) == policy["env_sha256"], "configuration approval mismatch")


def deploy(sha, *, upgrade_digest=None):
    import fcntl
    require(os.geteuid() == 0 and sys.version_info >= (3,12), "requires installed root runtime, Python 3.12+")
    os.umask(0o077)
    manual = upgrade_digest is not None
    (check_upgrade_gates if manual else check_activation)()
    preflight()
    trusted(ETC)
    for p in (STATE, STATE/"home", REPO, BACKUPS, ENV_FILE):
        trusted(p, private=True)
    trusted(BASE)
    policy_path = ETC / ("upgrade-14-to-15-approved.json" if manual else "continuous-policy.json")
    frozen = ETC / "docker-compose.test.yml"
    policy = read_upgrade_policy(policy_path, upgrade_digest) if manual else read_continuous_policy(policy_path)
    def admit(git):
        if manual:
            check_upgrade_release(git, sha, policy_path, upgrade_digest, policy, frozen)
        else:
            return check_release(git, sha, policy_path, policy, frozen)

    with gate_operation_lock(), (STATE / "deploy.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        active = STATE / "in-progress"
        require(not active.exists(), "unfinished deployment requires local operator")
        git = ["git","--git-dir",str(REPO)]
        require(run(*git,"remote","get-url","origin") == "https://github.com/MTZBRN/CarServiceApp.git", "unexpected source")
        release = admit(git)
        automatic = policy.get("mode") == "test-nullable-columns-v1"
        target = release[1] if automatic else policy["migrations"]
        check_not_deployed(sha)
        run_id = uuid.uuid4().hex
        tag = sha + "-" + run_id
        images_file = STATE / (run_id+".images.json")
        images_file.write_text(json.dumps({"services":{
            name:{"image":f"{PROJECT}-{name}:{tag}"} for name in SERVICES}}))
        compose = ["docker","compose","--project-name",PROJECT,"--project-directory",str(ETC),
                   "--env-file",str(ENV_FILE),"-f",str(frozen),"-f",str(images_file)]
        def dc(*args, timeout=120):
            return run(*compose,*args,env={"APP_IMAGE_TAG":tag},timeout=timeout)
        model = json.loads(dc("config","--format","json"))
        validate_rendered_model(model, tag, json.loads(frozen.read_text()))
        check_mount_layout()
        previous = containers()
        if manual:
            require({name: row["id"] for name, row in previous.items()} == policy["current_ids"],
                    "manual upgrade target identities changed")
        require(all(c["status"] == "running" for c in previous.values()), "TEST baseline not running")
        smoke()
        for c in previous.values():
            require(run("docker","inspect","-f","{{.State.Health.Status}}",c["id"]) == "healthy",
                    "unhealthy baseline")
        record = {"revision":sha,"run":run_id,"previous":previous,"images":{}}
        if manual:
            record.update(operation="test-upgrade-14-to-15", approval_sha256=upgrade_digest,
                          gate_d_acceptance_sha256=policy["gate_d_acceptance_sha256"])
        journal = STATE / (run_id+".json")
        def checkpoint(stage):
            record["stage"] = stage
            draft = journal.with_suffix(".tmp")
            draft.write_text(json.dumps(record,sort_keys=True)+"\n")
            draft.replace(journal)
            print(f"TEST {run_id} {sha} {stage}",flush=True)
        active.write_text(run_id+"\n")
        checkpoint("building")
        for name, c in previous.items():
            c["rollback_tag"] = f"{PROJECT}-{name}:rollback-{run_id}"
            run("docker","image","tag",c["image"],c["rollback_tag"])
        for name, subtree in (("backend","Backend/CarServiceShop"),("frontend","Frontend")):
            with tempfile.TemporaryDirectory(dir=STATE) as tmp:
                archive = Path(tmp)/"source.tar"
                iid = Path(tmp)/"image.id"
                run(*git,"archive","--format=tar","--output="+str(archive),sha+":"+subtree)
                image = model["services"][name]["image"]
                with archive.open("rb") as source:
                    run("docker","build","--quiet","--iidfile",str(iid),"--label","org.opencontainers.image.revision="+sha,
                        "--tag",image,"-",stdin=source,timeout=1200)
                record["images"][name] = iid.read_text().strip()
        current = containers()
        require(all(current[n]["id"] == c["id"] and current[n]["status"] == "running"
                    for n,c in previous.items()), "TEST changed during build")
        if automatic:
            schema = release_schema(record["images"]["backend"], policy["migrations"][-1], target)
        require(admit(git) == release, "release changed during build")
        checkpoint("stopping")
        for name in ("frontend","backend"):
            run("docker","stop","--time","45",previous[name]["id"])
        stopped = containers()
        require(all(c["status"] == "exited" and c["id"] == previous[n]["id"] for n,c in stopped.items()), "writers not stopped")
        protect_storage()
        absent_sidecars = [p for suffix in ("-wal", "-shm") if not os.path.lexists(p := DB.with_name(DB.name + suffix))]
        record["before_migrations"] = verify_migration_history(
            policy["before_migrations"] if manual else policy["migrations"])
        checkpoint("backing-up")
        backup = storage.backup(DB,UPLOADS,BACKUPS,quiesced=True)
        record["backup"] = str(backup)
        checkpoint("verifying-backup")
        if automatic:
            rehearse_backup(backup, record["before_migrations"], target, schema, record["images"]["backend"])
            require(admit(git) == release, "release changed before live startup")
        else:
            verify_backup(backup, record["before_migrations"], policy["max_upload_bytes"] if manual else None)
        adopt_backup_sidecars(absent_sidecars)
        if manual:
            admit(git)
        checkpoint("starting-backend")
        dc("up","-d","--no-build","--pull","never","--no-deps","--wait","--wait-timeout","180","backend",timeout=240)
        require(containers()["backend"]["image"] == record["images"]["backend"], "unexpected backend image")
        verify_migration_history(target)
        if automatic:
            validate_result(DB, UPLOADS, backup, target, schema)
        before = storage.database_info(backup/"database.sqlite")
        after = storage.database_info(DB)
        require(all(after.get(table) == count for table,count in before.items() if table != "__EFMigrationsHistory"),
                "existing business table counts changed during migration")
        if manual:
            require(storage.inventory(UPLOADS) == json.loads((backup / "manifest.json").read_text())["uploads"],
                    "uploads changed during migration")
            check_upgrade_gates()
            require(read_upgrade_policy(policy_path, upgrade_digest) == policy,
                    "manual upgrade approval changed before frontend")
        checkpoint("starting-frontend")
        dc("up","-d","--no-build","--pull","never","--no-deps","--wait","--wait-timeout","180","frontend",timeout=240)
        running = containers()
        require(all(c["status"] == "running" and c["image"] == record["images"][n] for n,c in running.items()),
                "running revision mismatch")
        smoke()
        record["after_migrations"] = target
        if automatic:
            require(admit(git) == release, "release changed before acceptance")
            if target != policy["migrations"]:
                persist_policy(policy_path, dict(policy, migrations=target, migrations_tree=release[0]))
        checkpoint("healthy")
        active.unlink()


if __name__ == "__main__":
    try:
        if len(sys.argv) == 1:
            deploy(revision_from(sys.stdin.read(42)))
        else:
            require(len(sys.argv) == 4 and sys.argv[1] == "--manual-14-to-15"
                    and os.geteuid() == 0 and os.isatty(0) and os.isatty(2),
                    "manual TEST upgrade requires the authorized root console")
            deploy(revision_from(sys.argv[2] + "\n"), upgrade_digest=sys.argv[3])
    except Exception as exc:
        # Child process messages, configuration and paths may contain credentials or customer data.
        reason = str(exc) if isinstance(exc,Refused) else type(exc).__name__
        print("TEST deployment refused or interrupted ("+reason+"); inspect the private local journal.",file=sys.stderr)
        sys.exit(1)
