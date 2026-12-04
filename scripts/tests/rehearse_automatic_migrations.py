"""Run only on a fresh Linux Docker runner. All fixture storage is temporary."""
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import ExitStack, closing
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_deploy as d

BASELINE = "b283200"  # reviewed main with exactly fifteen migrations


def cmd(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def main():
    if os.geteuid() != 0:
        raise SystemExit("use sudo on a disposable Linux Docker runner")
    os.umask(0o077)
    if cmd("docker", "ps", "-aq"):
        raise SystemExit("requires an empty disposable Docker daemon")
    with tempfile.TemporaryDirectory(dir="/var/tmp") as tmp, ExitStack() as stack:
        root = Path(tmp)
        state, etc, data, uploads = [root/n for n in ("state", "etc", "data", "uploads")]
        for path in (state, state/"home", etc, etc/"baseline", root/"backups", data, uploads, state/"gate-d"):
            path.mkdir(mode=0o700)
        for path in (data, uploads):
            os.chown(path, 1654, 1654)
        project = "carservice-fixture-" + secrets.token_hex(4)
        repo = state/"source.git"
        # Local copies of reviewed commits stand in for GitHub's authenticated fetch.
        source = Path.cwd()
        old = cmd("git", "-c", "safe.directory=*", "rev-parse", BASELINE)
        tip = cmd("git", "-c", "safe.directory=*", "rev-parse", "HEAD")
        bundle = root/"fixture.bundle"
        cmd("git", "-c", f"safe.directory={source}", "bundle", "create", str(bundle), "--all", "HEAD")
        cmd("git", "clone", "--bare", str(bundle), str(repo))
        git = ["git", "--git-dir", str(repo)]
        cmd(*git, "remote", "set-url", "origin", "https://github.com/MTZBRN/CarServiceApp.git")
        env = etc/"environment"
        env.write_text("JWT_KEY=" + secrets.token_hex(48) +
                       "\nJWT_ISSUER=urn:fixture:issuer\nJWT_AUDIENCE=urn:fixture:client\n")
        os.environ.update(DATA_PATH=str(data), UPLOADS_PATH=str(uploads), FRONTEND_BIND_PORT="5174")
        frozen = etc/"docker-compose.test.yml"
        model = json.loads(cmd("docker","compose","-p",project,"--env-file",str(env),"config","--format","json"))
        for name, service in model["services"].items():
            service.pop("build")
            service["image"] = project + "-" + name + ":${APP_IMAGE_TAG}"
        for mount in model["services"]["backend"]["volumes"]:
            mount["bind"] = {"create_host_path": False}
        # Never persist real credentials. The model contains only the generated fixture key.
        frozen.write_text(json.dumps(model))
        native = etc/"baseline/compose.json"
        native.write_bytes(frozen.read_bytes())
        accepted = state/"gate-d/accepted-authority.json"
        accepted.write_text("{}")
        (etc/"actions-enabled").touch()
        for path in (env, frozen, native, accepted):
            path.chmod(0o600)
        tree = cmd(*git, "rev-parse", old + ":" + d.MIGRATIONS_PATH)
        ids, _ = d.migration_blobs(git, tree)
        assert len(ids) == 15
        policy = dict(mode="continuous-test-v1", branch="main", storage_layout=d.STORAGE_LAYOUT,
                      migrations_tree=tree, migrations=ids, env_sha256=d.storage.digest(env),
                      compose_sha256=d.storage.digest(native), frozen_compose_sha256=d.storage.digest(frozen),
                      gate_d_acceptance_sha256=d.storage.digest(accepted))
        policyfile = etc/"continuous-policy.json"
        d.persist_policy(policyfile, policy)
        settings = dict(STATE=state, ETC=etc, REPO=repo, BASE=root, DATA=data, DB=data/"app.db",
                        UPLOADS=uploads, BACKUPS=root/"backups", ENV_FILE=env, LIVE_COMPOSE=native,
                        PROJECT=project, NETWORK=project+"_workshop")
        stack.enter_context(patch.multiple(d, **settings))
        dc = ["docker","compose","-p",project,"--env-file",str(env),"-f",str(frozen)]
        os.environ["APP_IMAGE_TAG"] = "initial"
        stack.callback(subprocess.run, [*dc,"down","-v","--remove-orphans"], check=False)
        for name, subtree in (("backend","Backend/CarServiceShop"),("frontend","Frontend")):
            archive = root/(name+".tar")
            cmd(*git,"archive","--output="+str(archive),old+":"+subtree)
            with archive.open("rb") as stream:
                cmd("docker","build","-q","-t",project+"-"+name+":initial","-",stdin=stream)
        cmd(*dc,"up","-d","--wait","--wait-timeout","180")
        cmd(*dc,"stop")
        with closing(sqlite3.connect(data/"app.db")) as con, con:
            con.execute("INSERT INTO Customers(Id,Name,PhoneNumber) VALUES(1,'Fictional owner','555')")
            con.execute("INSERT INTO Vehicles(Id,LicensePlate,Make,Model,Year,CustomerId) VALUES(1,'FIXTURE','Fixture','One',2020,1)")
            con.execute("INSERT INTO ServiceJobs(Id,VehicleId,Date,Description,LaborCost,IsCompleted) VALUES(1,1,'2026-01-01','Fixture',100,0)")
        (uploads/"fixture.txt").write_text("fictional upload")
        os.chown(uploads/"fixture.txt", 1654, 1654)
        cmd(*dc,"up","-d","--no-build","--wait","--wait-timeout","180")
        original_run = d.run
        def local_fetch(*args, **kwargs):
            if list(args[:4]) == [*git, "fetch"]:
                return ""
            return original_run(*args, **kwargs)
        # Host installation and remote GitHub identity are covered by policy tests.
        def fixture_trusted(path, private=False):
            assert path.is_relative_to(root)
            for entry in (path, *path.relative_to(root).parents):
                item = root/entry
                assert not item.is_symlink() and item.stat().st_uid == 0 and not item.stat().st_mode & 0o022
            if private:
                assert not path.stat().st_mode & 0o077
        stack.enter_context(patch.object(d, "trusted", side_effect=fixture_trusted))
        stack.enter_context(patch.object(d, "preflight"))
        stack.enter_context(patch.object(d, "check_ci"))
        stack.enter_context(patch.object(d, "run", side_effect=local_fetch))
        for sha in (old, tip):
            cmd(*git, "update-ref", "refs/remotes/origin/main", sha)
            if sha == tip:
                d.persist_policy(policyfile, dict(policy, mode="test-nullable-columns-v1"))
            d.deploy(sha)
        final = d.read_continuous_policy(policyfile)
        assert final["migrations"] == d.migration_state() and len(final["migrations"]) >= 16
        assert not (state/"in-progress").exists()
        d.smoke()
        print("Populated 15-to-15 and automatic appended migrations passed", flush=True)


if __name__ == "__main__":
    main()
