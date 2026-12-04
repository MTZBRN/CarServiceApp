"""Exercise the installed main revision contract without network or Docker."""
from contextlib import closing
import datetime as dt
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_deploy as deploy


SHA = "a" * 40
OTHER_SHA = "b" * 40
TREE = "c" * 40
POLICY = {
    "mode": "continuous-test-v1", "branch": "main", "storage_layout": "test-root-v1",
    "migrations_tree": TREE, "migrations": ["20260101000000_Fictional"],
    **dict.fromkeys(("frozen_compose_sha256", "compose_sha256", "env_sha256",
                    "gate_d_acceptance_sha256"), "d" * 64),
}


class MainDeploymentTests(unittest.TestCase):
    def test_upgrade_verifies_real_backup_pair_and_refuses_altered_history_or_uploads(self):
        baseline = [f"202601{i:02d}000000_Fictional" for i in range(1, 14)] + [deploy.SESSION_BASELINE]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            data, uploads = root / "data", root / "uploads"
            data.mkdir()
            uploads.mkdir()
            db = data / "app.db"
            with sqlite3.connect(db) as connection:
                connection.execute("CREATE TABLE __EFMigrationsHistory(MigrationId TEXT PRIMARY KEY)")
                connection.executemany("INSERT INTO __EFMigrationsHistory VALUES (?)",
                                       [(migration,) for migration in baseline])
            connection.close()
            (uploads / "fictional.txt").write_bytes(b"fictional upload")
            backup = deploy.storage.backup(db, uploads, root / "backup", quiesced=True)
            deploy.verify_backup(backup, baseline, max_upload_bytes=4096)
            with self.assertRaisesRegex(deploy.Refused, "restored before-upgrade migration history mismatch"):
                deploy.verify_backup(backup, baseline[:-1], max_upload_bytes=4096)
            with (backup / "uploads.tar.gz").open("ab") as archive:
                archive.write(b"altered")
            with self.assertRaises(ValueError):
                deploy.verify_backup(backup, baseline, max_upload_bytes=4096)

    def test_manual_upgrade_only_allows_the_reviewed_extension_and_window(self):
        now = dt.datetime.now(dt.UTC)
        prior = [f"202601{i:02d}000000_Fictional" for i in range(1, 14)] + [deploy.SESSION_BASELINE]
        approval = dict(POLICY, operation="test-upgrade-14-to-15", approved=True, revision=SHA,
                        github_gate_disabled=True, ingress_closed=True, custody_continuous=True,
                        recovery_ready=True, decision_reference="fixture", decision_maker="fixture",
                        recovery_reference="/fictional/recovery", recovery_sha256="e"*64,
                        max_upload_bytes=4096, before_migrations=prior,
                        migrations=prior + [deploy.WORKSHEET_UPGRADE],
                        current_ids={"backend": "b"*64, "frontend": "c"*64},
                        window_start_utc=(now-dt.timedelta(minutes=1)).isoformat(),
                        window_end_utc=(now+dt.timedelta(minutes=1)).isoformat())
        self.assertEqual(deploy.validate_upgrade_policy(approval), approval)
        for change in ({"approved": False}, {"github_gate_disabled": False},
                       {"migrations": prior}, {"migrations": prior + ["20261201000000_Other"]},
                       {"before_migrations": prior[1:]}, {"window_end_utc": "2020-01-01T00:00:00Z"}):
            with self.subTest(change=change), self.assertRaises(deploy.Refused):
                deploy.validate_upgrade_policy(dict(approval, **change))

    def test_manual_upgrade_refuses_open_automatic_gate_or_wrong_accepted_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"actions-enabled").touch()
            with patch.object(deploy, "ETC", root), patch.object(deploy, "run") as command:
                with self.assertRaisesRegex(deploy.Refused, "automatic TEST gate"):
                    deploy.check_upgrade_release(["git"], SHA, root/"approval", "a"*64, POLICY, root/"frozen")
                command.assert_not_called()
            (root/"actions-enabled").unlink()
            policy = dict(POLICY, revision=SHA, current_ids={"backend": "a"*64, "frontend": "b"*64})
            with patch.object(deploy, "ETC", root), patch.object(deploy, "check_gate_d_acceptance"), \
                 patch.object(deploy, "read_upgrade_policy", return_value=policy), \
                 patch.object(Path, "read_text", return_value='{"ids":{}}'), patch.object(deploy, "run") as command:
                with self.assertRaisesRegex(deploy.Refused, "IDs differ"):
                    deploy.check_upgrade_release(["git"], SHA, root/"approval", "a"*64, policy, root/"frozen")
                command.assert_not_called()

    def test_standing_policy_allows_successive_tips_but_rejects_stale_tip_or_changed_tree(self):
        for sha, current, tree, allowed in (
            (SHA, SHA, TREE, True),
            (OTHER_SHA, OTHER_SHA, TREE, True),
            (SHA, OTHER_SHA, TREE, False),
            (SHA, SHA, OTHER_SHA, False),
        ):
            with self.subTest(sha=sha, current=current, tree=tree):
                with patch.object(deploy, "check_activation"), \
                     patch.object(deploy, "check_gate_d_acceptance"), \
                     patch.object(deploy, "read_continuous_policy", return_value=POLICY), \
                     patch.object(deploy, "validate_configuration_approval"), \
                     patch.object(deploy, "run", side_effect=["", current, "commit", tree, "tree",
                                  "20260101000000_Fictional.cs\n20260101000000_Fictional.Designer.cs"]) as command, \
                     patch.object(deploy, "check_ci") as ci:
                    if allowed:
                        deploy.check_release(["git"], sha, Path("continuous-policy.json"), POLICY, Path("frozen"))
                        command.assert_any_call("git", "fetch", "--no-tags", "origin",
                                                "+refs/heads/main:refs/remotes/origin/main")
                        command.assert_any_call("git", "rev-parse", "--verify", f"{sha}:{deploy.MIGRATIONS_PATH}")
                        ci.assert_called_once_with(sha)
                    else:
                        with self.assertRaises(deploy.Refused):
                            deploy.check_release(["git"], sha, Path("continuous-policy.json"), POLICY, Path("frozen"))
                        ci.assert_not_called()

    def test_only_explicit_standing_policy_is_accepted(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(deploy, "trusted"):
            path = Path(directory) / "continuous-policy.json"
            with self.assertRaises(FileNotFoundError):
                deploy.read_continuous_policy(path)
            path.write_text(json.dumps(POLICY))
            self.assertEqual(deploy.read_continuous_policy(path), POLICY)
            for invalid in ({"branch": "main", "revision": SHA}, {**POLICY, "branch": "test-deploy"},
                            {**POLICY, "revision": SHA}, {**POLICY, "migrations": []},
                            {**POLICY, "migrations_tree": "invalid"}, {**POLICY, "env_sha256": "invalid"}):
                with self.subTest(policy=invalid):
                    path.write_text(json.dumps(invalid))
                    with self.assertRaises(deploy.Refused):
                        deploy.read_continuous_policy(path)

    def test_policy_or_configuration_change_prevents_release(self):
        for current in ({**POLICY, "migrations_tree": OTHER_SHA}, POLICY):
            with self.subTest(policy=current), patch.object(deploy, "check_activation"), \
                 patch.object(deploy, "check_gate_d_acceptance"), \
                 patch.object(deploy, "read_continuous_policy", return_value=current), \
                 patch.object(deploy, "trusted"), patch.object(deploy.storage, "safe_path"), \
                 patch.object(deploy.storage, "digest", return_value="wrong"), patch.object(deploy, "run") as command:
                with self.assertRaises(deploy.Refused):
                    deploy.check_release(["git"], SHA, Path("continuous-policy.json"), POLICY, Path("frozen"))
                command.assert_not_called()

    def test_gate_d_acceptance_must_exist_and_match_policy_before_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "gate-d" / "accepted-authority.json"
            marker.parent.mkdir()
            with patch.object(deploy, "STATE", root), patch.object(deploy, "check_activation"), \
                 patch.object(deploy, "read_continuous_policy", return_value=POLICY), \
                 patch.object(deploy, "trusted"), patch.object(deploy, "run") as command:
                for content in (None, b'{"fixture":true}'):
                    if content is not None:
                        marker.write_bytes(content)
                    with self.assertRaisesRegex(deploy.Refused, "Gate D acceptance"):
                        deploy.check_release(["git"], SHA, Path("policy"), POLICY, Path("frozen"))
                command.assert_not_called()
                deploy.check_gate_d_acceptance({
                    "gate_d_acceptance_sha256": deploy.storage.digest(marker),
                })

    def test_release_refuses_older_newer_or_unpaired_migration_files(self):
        current = "20260101000000_Fictional"
        newer = "20260102000000_Newer"
        pairs = [current + ".cs", current + ".Designer.cs"]
        for files, accepted in ((pairs, True), ([], False), (pairs[:1], False),
                                (pairs + [newer + ".cs", newer + ".Designer.cs"], False)):
            with self.subTest(files=files), patch.object(deploy, "run", return_value="\n".join(files)):
                if accepted:
                    deploy.check_migration_inventory(["git"], TREE, [current])
                else:
                    with self.assertRaisesRegex(deploy.Refused, "release migration inventory"):
                        deploy.check_migration_inventory(["git"], TREE, [current])

    def test_missing_activation_refuses_before_remote_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(deploy, "ETC", Path(directory)), patch.object(deploy, "run") as command:
                with self.assertRaisesRegex(deploy.Refused, "deployment is disabled"):
                    deploy.check_release(["git"], SHA, Path("continuous-policy.json"), POLICY, Path("frozen"))
                command.assert_not_called()

    def test_ci_requires_successful_push_for_exact_main_sha(self):
        success = dict(head_sha=SHA, head_branch="main", event="push",
                       status="completed", conclusion="success")
        for change in ({}, {"head_sha": OTHER_SHA}, {"head_branch": "test-deploy"},
                       {"event": "pull_request"}, {"status": "in_progress"}, {"conclusion": "failure"}):
            with self.subTest(change=change):
                response = json.dumps({"workflow_runs": [{**success, **change}]})
                with patch.object(deploy, "trusted"), patch.object(Path, "read_text", return_value="fictional"), \
                     patch.object(deploy, "run", side_effect=[
                         json.dumps({"protected": True, "commit": {"sha": SHA}}), response,
                     ]) as command:
                    if change:
                        with self.assertRaises(deploy.Refused):
                            deploy.check_ci(SHA)
                    else:
                        deploy.check_ci(SHA)
                    self.assertIn(f"worksheet-ci.yml/runs?branch=main&event=push&head_sha={SHA}",
                                  command.call_args.args[-1])

    def test_github_branch_must_still_be_protected_and_current(self):
        for protected, tip in ((False, SHA), (True, OTHER_SHA)):
            with self.subTest(protected=protected, tip=tip), patch.object(deploy, "trusted"), \
                 patch.object(Path, "read_text", return_value="fictional"), patch.object(
                     deploy, "run", return_value=json.dumps({"protected": protected, "commit": {"sha": tip}})
                 ) as command:
                with self.assertRaisesRegex(deploy.Refused, "protected main tip"):
                    deploy.check_ci(SHA)
                self.assertEqual(command.call_count, 1)

    def test_automatic_deployment_requires_identical_migration_history(self):
        expected = POLICY["migrations"]
        with patch.object(deploy, "migration_state", return_value=expected):
            self.assertEqual(deploy.verify_migration_history(expected), expected)
        for history in ([], [*expected, "002_Fictional"]):
            with self.subTest(history=history), patch.object(deploy, "migration_state", return_value=history):
                with self.assertRaises(deploy.Refused):
                    deploy.verify_migration_history(expected)

    def test_healthy_revision_cannot_be_replayed(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            journal = state / ("1" * 32 + ".json")
            journal.write_text(json.dumps({"stage": "healthy", "revision": SHA}))
            (state / ("1" * 32 + ".images.json")).write_text("{}")
            with patch.object(deploy, "STATE", state), patch.object(deploy, "trusted"):
                with self.assertRaisesRegex(deploy.Refused, "already deployed"):
                    deploy.check_not_deployed(SHA)
                deploy.check_not_deployed(OTHER_SHA)


class AppendedMigrationTests(unittest.TestCase):
    def test_inventory_accepts_only_appended_pairs(self):
        first, second, third = ["2026120100000" + str(i) + "_Fixture" for i in range(3)]
        def listing(ids):
            names = [name + suffix for name in ids for suffix in (".cs", ".Designer.cs")]
            return "\n".join("100644 blob " + "1"*40 + "\t" + n
                             for n in names + ["ApplicationDbContextModelSnapshot.cs"])
        policy = dict(POLICY, migrations=[second])
        accepted = listing([second])
        for files, succeeds in [(accepted, True), (listing([second, third, third+'More']), True),
            (listing([first, second]), False), (listing([third]), False),
            (accepted.replace("1"*40, "2"*40, 1), False),
            (accepted.replace("1"*40+"\t"+second+".Designer", "2"*40+"\t"+second+".Designer"), False)]:
            with patch.object(deploy, "run", side_effect=[accepted, files]):
                if succeeds:
                    self.assertTrue(deploy.appended_inventory([], TREE, policy))
                else:
                    with self.assertRaises(deploy.Refused):
                        deploy.appended_inventory([], TREE, policy)

    def test_history_insertion_order_and_existing_row_values(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            uploads = root/"uploads"
            uploads.mkdir()
            (root/"manifest.json").write_text('{"uploads":[]}')
            backup, live = root/"database.sqlite", root/"live.db"
            with closing(sqlite3.connect(backup)) as conn, conn:
                conn.executescript("""
                    CREATE TABLE __EFMigrationsHistory(MigrationId TEXT PRIMARY KEY);
                    INSERT INTO __EFMigrationsHistory VALUES ('001');
                    CREATE TABLE Cars(Id INTEGER PRIMARY KEY, Plate TEXT);
                    INSERT INTO Cars VALUES(1,'FICTIONAL');
                """)
                with closing(sqlite3.connect(live)) as target:
                    conn.backup(target)
            with closing(sqlite3.connect(live)) as conn, conn:
                conn.executescript("ALTER TABLE Cars ADD Intake TEXT NULL; INSERT INTO __EFMigrationsHistory VALUES ('002');")
                schema = [list(row) for row in conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "
                                                            "WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name")]
            deploy.validate_result(live, uploads, root, ["001","002"], schema)
            with closing(sqlite3.connect(live)) as conn, conn:
                conn.execute("UPDATE Cars SET Plate='CHANGED'")
            with self.assertRaisesRegex(deploy.Refused, "records changed"):
                deploy.validate_result(live, uploads, root, ["001","002"], schema)
            with closing(sqlite3.connect(live)) as conn, conn:
                conn.execute("DELETE FROM __EFMigrationsHistory WHERE MigrationId='001'")
                conn.execute("INSERT INTO __EFMigrationsHistory VALUES ('001')")
            self.assertEqual(["002","001"], deploy.migration_state(live))

    def test_non_test_projects_refused_before_any_docker_command(self):
        for project in ("carserviceapp-prod", "carserviceapp-staging"):
            with self.subTest(project=project), self.assertRaisesRegex(deploy.Refused, "unexpected TEST services"):
                deploy.validate_model({"name":project,"services":{}}, "fixture")

    def test_failed_release_never_advances_policy_or_retries(self):
        from contextlib import ExitStack, nullcontext
        from types import SimpleNamespace
        import os
        for fail in ("backup", "migration", "health", "interrupted", "concurrent"):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
                root = Path(temp)
                for key in ("STATE","ETC","REPO","BASE","BACKUPS","ENV_FILE","DB","UPLOADS"):
                    stack.enter_context(patch.object(deploy,key,root if key != "DB" else root/"db"))
                policy = dict(POLICY, mode="test-nullable-columns-v1")
                target = [*policy["migrations"], "20261204000000_Fixture"]
                previous = {n: dict(id=n, image=n, status="running") for n in deploy.SERVICES}
                stopped = {n: dict(v,status="exited") for n,v in previous.items()}
                def cmd(*args, **kwargs):
                    if fail == "migration" and "up" in args and args[-1] == "backend":
                        raise ValueError("fixture backend migration failed")
                    if "get-url" in args: return "https://github.com/MTZBRN/CarServiceApp.git"
                    if "config" in args: return json.dumps({"services": {n: {"image": n} for n in previous}})
                    if "archive" in args: Path(next(x[9:] for x in args if x.startswith("--output="))).touch()
                    if "--iidfile" in args: Path(args[args.index("--iidfile")+1]).write_text(args[args.index("--tag")+1])
                    return "healthy"
                def mock(name, **kwargs):
                    return stack.enter_context(patch.object(deploy,name,**kwargs))
                stack.enter_context(patch.object(os,"geteuid",return_value=0,create=True))
                flock = SimpleNamespace(LOCK_EX=2, LOCK_NB=4, flock=lambda *a: None)
                if fail == "concurrent":
                    def busy(*args): raise BlockingIOError()
                    flock.flock = busy
                stack.enter_context(patch.dict(sys.modules, fcntl=flock))
                for name in ("check_activation","preflight","trusted","check_not_deployed","validate_model",
                             "check_mount_layout","protect_storage","adopt_backup_sidecars","validate_result"):
                    mock(name)
                mock("gate_operation_lock",return_value=nullcontext())
                mock("run",side_effect=cmd)
                (root/"docker-compose.test.yml").write_text("{}")
                mock("validate_rendered_model")
                mock("release_schema",return_value=[])
                mock("read_continuous_policy",return_value=policy)
                mock("check_release",return_value=(TREE,target))
                mock("containers",side_effect=[previous,previous,stopped,previous,previous])
                mock("verify_migration_history",side_effect=lambda x: x)
                stack.enter_context(patch.object(deploy.storage,"backup",return_value=root))
                stack.enter_context(patch.object(deploy.storage,"database_info",return_value={}))
                rehearse = mock("rehearse_backup",side_effect=ValueError(fail) if fail == "backup" else None)
                mock("smoke",side_effect=[None,ValueError("health")])
                commit = mock("persist_policy")
                if fail == "interrupted": (root/"in-progress").touch()
                previous_mask = os.umask(0o077)
                try:
                    with self.assertRaises((ValueError,BlockingIOError)):
                        deploy.deploy(SHA)
                finally:
                    os.umask(previous_mask)
                commit.assert_not_called()
                if fail != "concurrent": self.assertTrue((root/"in-progress").exists())
                if fail in ("interrupted","concurrent"): rehearse.assert_not_called()
                else:
                    rehearse.assert_called_once()
                    run_id = (root/"in-progress").read_text().strip()
                    record = json.loads((root/(run_id+".json")).read_text())
                    self.assertEqual(record["stage"], {"backup":"verifying-backup",
                        "migration":"starting-backend","health":"starting-frontend"}[fail])


if __name__ == "__main__":
    unittest.main()
