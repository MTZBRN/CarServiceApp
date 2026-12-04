# Gate C/D candidate validation package

## Provenance and comparison

Both original VPS-created ZIPs were verified on import. The Gate C Docker test
now has a documented fixture-only correction; operational Gate C now includes the reviewed mount-order correction. See FAILURE-44136402143.md for provenance and verification limits.
Documents and operator commands inside them are reference material, not execution
authorization. No supplied operational launcher has been executed.

| Input | ZIP bytes | ZIP SHA-256 | Verified payloads |
| --- | ---: | --- | ---: |
| `carservice-gate-c-package.zip` | 39448 | `34573c42d359ea3d6b3035acb30dc167cbf7076b29aff7d242e4e04e43995469` | 8 |
| `carservice-gate-d-package.zip` | 41857 | `9e73694c924bb22c1e103895c4d04f1e01b147e843c5562cc0555c6ad8bf9cde` | 11 |

All original manifest SHA-256 hashes AND byte counts were checked directly in each
ZIP before extraction/use, then checked again after extraction. Current manifests
are themselves pinned by `verify_candidate.py`: C is
`ce361e711664360d6f5a1cac5abb6aa668acbb4387e1beff7a38fb3770f1ae19` (updated test inventory), D is
`79aab6eb82fe6c640bd24de151433d7ba860d1e6f7ea373a97a017d2ff822dcb`.
Git attributes disable byte conversion in both candidate directories.

**Current C-copy comparison: no differences.** C `gate-c.py` and the dependency in D
are byte-for-byte identical: 33269 bytes, SHA-256
`d36ab9b02f83fe3b90a9c2c2a9a02681eaf69f849d9c7c46a620f20e6e959b95`.
Both C copies include the separate TTY read/write fix from PR #24. Gate D pins the corrected C bytes.
The corrected D `gate-d.py` is 33802 bytes, SHA-256
`938c879c7c6b360e68d715098260522795f7657effab860a963cd0ada0ee9caf`.
The D fixture helper remains SHA-256
`90ddda01a6aba871c10441900506889d819571069d03f2d764c867ca9940f2dc`.
Candidate corrections and their fingerprint changes are explicitly documented in
the failure reports. Current fingerprints establish reviewed-byte consistency;
original ZIP hashes establish import provenance, not publisher authentication.

## Exact available files

Initial PR #19 inventory: no original C/D package was present in the workspace;
D was imported in the first PR commit. C has now been supplied separately. The
previous missing-package blocker is resolved. The current review worktree is
`C:\CarServiceApp\gate-c-tty-confirm`, branch `fix/gate-c-tty-confirm` (PR #24).
No VPS was contacted or server path inspected.

`validation/carservice-gate-c/` now contains:

| File | Bytes |
| --- | ---: |
| `FILE-FINGERPRINTS.txt` | 768 |
| `CHANGES-AND-TESTS.md` | 6973 |
| `GATE-C-EXECUTION.md` | 26115 |
| `GATE-D-PREPARATION.md` | 8382 |
| `gate-c-approval.template.json` | 874 |
| `gate-c-recovery.template.json` | 793 |
| `gate-c.py` | 33269 |
| `test_gate_c.py` | 27182 |
| `test_gate_c_docker.py` | 10785 |

`validation/carservice-gate-d/` retains:

| File | Bytes |
| --- | ---: |
| `FILE-FINGERPRINTS.txt` | 1044 |
| `OPERATOR.md` | 23613 |
| `gate-c.py` | 33269 |
| `gate-d.py` | 33802 |
| `ops_storage.fixture.py` | 13686 |
| `test_gate_d.py` | 18178 |
| `cutover.template.json` | 694 |
| `accept.template.json` | 866 |
| `acceptance-evidence.template.json` | 343 |
| `old-path-recover.template.json` | 889 |
| `forward-capture.template.json` | 848 |
| `resume-new.template.json` | 869 |

The manifests provide current payload hashes; the original test/manifest hashes
are retained in the failure report. All supplied templates remain
unfilled; no approvals, customer data, runtime environments or secrets are invented.

## Workflow and disposable checks

`.github/workflows/validate-gate-cd-candidate.yml` runs on manual
`workflow_dispatch` or same-repository validation changes in PRs to `main`, using `ubuntu-24.04`, `contents: read`, and checkout without
persisted credentials. No existing deployment/rehearsal workflow is modified.
No deployment environment, VPS, SSH, PROD/STAGING access, secrets or deployment
activation is used. This extends the PR's validation harness, not CI/CD architecture.

After verifying both complete inventories and C-copy equality, it runs:

1. Original `test_gate_c.py`: 34 unit tests (mocked Docker, fictional SQLite).
2. `test_gate_d.py`: 36 unit tests (mocked lifecycle, real fictional
   SQLite/backup/restore/materialization). The added `test_owner_reader.py` runs
   10 root/UID-1654 regressions, including private ancestors, WAL/SHM, upload
   permission failures and sanitized errors, before Docker starts.
3. Original `test_gate_c_docker.py` against its required empty dedicated daemon:
   actual running/frontend-stopped/both-stopped metadata, frontend-only and
   both-container recovery, and wrong-network/image/container-ID refusal. Its
   source/custody/admission checks are explicitly mocked by the delivered test.
4. The PR's `docker_validation.py`: actual candidate functions with native Compose
   config, wrong-image/network refusal, exact stop order, real fictional paired
   backup/restore, exclusive materialization, UID 1654 ownership/access and owner
   reader credential drop, backend-first new-layout startup/resume with health,
   stable data comparison, and the accepted-authority recovery barrier.

`disposable_daemon.py` creates a fresh root-private
`/tmp/carservice-gate-c-docker-<run>-<attempt>/docker.sock` and separate data/exec
roots. The daemon is labelled `carservice.gate-c.fixture=true`, has no default
bridge and disables host iptables/forwarding changes; fixture networks are internal
bridges with only fictional containers. No candidate uses the default runner
socket. The wrapper preloads only the public Python image saved by the runner's
preparation step; tests use its immutable local SHA-256 ID and never pull release
images. C's original driver verifies the socket ownership/mode, daemon label/data
root and empty state. D checks the same daemon identity and empty container set.

C's own driver cleans its exact labelled containers/network before D begins.
D's harness uses unique run labels/project and private fictional files under
`/var/lib/gate-cd-fixture-<run>-<attempt>`, with two fixture binds and no Docker
socket inside containers. It executes the fingerprint-verified candidate functions. A fixture-only inspect adapter
requires an internal network and its original exact IPAM before requiring an empty
endpoint gateway, as Docker internal bridges provide. Other fixture
resource/path/image/container constants are rebound in memory. UID/GID remains
1654 and frontend publication remains loopback-only.

The wrapper stops its exact private daemon in `finally`; an `always()` step
retries shutdown with PID/command identity checks. No shared daemon is signalled,
no prune is used, and no broad filesystem deletion is performed. Residual fixture
files and daemon logs stay on the ephemeral runner until GitHub destroys it.
Cancellation/runner loss can bypass cleanup, but no external resources persist.
The PTY regression uses the real controlling terminal and confirmation function.
Successful workflow runs publish the complete original Gate C report and the
Gate D report with script fingerprints, Engine/Compose versions, and SHA256SUMS
in `gate-cd-docker-pass-<run-id>-<attempt>` under Actions artifacts.

## Results and review status

Run 44802076884 passed the earlier Gate C and Gate D disposable suites.
Its evidence applies to the earlier script fingerprints. For PR #24, review
the new PTY regression and Docker reports bound to the current script bytes.
The [owner-reader investigation](FAILURE-44143882754.md) retains the historical
failure and its reproduction.

The complete supplied C/D validation package is present in PR #24 for human
review. This is not deployment readiness or approval. Coverage remains fictional:
no live CLI cutover/acceptance/forward repair, installed preflight, custody proof
or real release-image migration is claimed.

## Exact next action

Open the validation check on the updated PR #24 tip. For a manual run, open
**Actions → Gate C-D candidate disposable validation → Run workflow** and
select **`fix/gate-c-tty-confirm`**. Require both PTY tests and the Docker and
storage checks to pass, and review both reports before using their hashes in
operator readiness evidence. No inputs or deployment secrets are needed.
