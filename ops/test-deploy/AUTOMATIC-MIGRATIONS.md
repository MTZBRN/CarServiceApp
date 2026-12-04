# Automatic nullable-column migrations for isolated TEST

Use this procedure on an already accepted TEST installation at migration 15, after review and merge. The existing restricted SSH command, protected-main push CI, TEST gates, Compose configuration, storage paths, backup tooling, network and locks remain authoritative. The manual 14-to-15 procedure still applies to older installations.

## One-time installation

Use a local root console on the TEST host. Set `reviewed` to the full merge SHA whose exact main push passed Workshop CI. Obtain it from the reviewed PR and corroborate it against protected main. These commands use the existing TEST mirror and preserve the original accepted inventory. They do not derive trust from the current database.

```bash
set -euo pipefail
umask 077
read -rp 'Reviewed CI-green main merge SHA: ' reviewed
[[ $reviewed =~ ^[0-9a-f]{40}$ ]]
state=/var/lib/carservice-test-deploy
etc=/etc/carservice-test-deploy
mirror=$state/source.git
exec 8<>"$state/gate-c-operation.lock" 9<>"$state/deploy.lock"
flock -xn 8
flock -xn 9
test ! -e "$state/in-progress"
git --git-dir="$mirror" fetch --no-tags origin +refs/heads/main:refs/remotes/origin/main
test "$(git --git-dir="$mirror" rev-parse refs/remotes/origin/main)" = "$reviewed"
stage=$(mktemp -d /root/carservice-test-install.XXXXXX)
git --git-dir="$mirror" show "$reviewed:scripts/test_deploy.py" > "$stage/test_deploy.py"
cp -p /usr/local/sbin/carservice-test-deploy "$stage/previous-helper"
cp -p "$etc/continuous-policy.json" "$stage/previous-policy.json"
install -o root -g root -m 0755 "$stage/test_deploy.py" /usr/local/sbin/.carservice-test-deploy.new
cmp "$stage/test_deploy.py" /usr/local/sbin/.carservice-test-deploy.new
mv -T /usr/local/sbin/.carservice-test-deploy.new /usr/local/sbin/carservice-test-deploy
/usr/bin/python3 -I -B - "$reviewed" <<'PY'
import runpy, sys
d = runpy.run_path('/usr/local/sbin/carservice-test-deploy')
path = d['ETC'] / 'continuous-policy.json'
policy = d['read_continuous_policy'](path)
if policy['mode'] != 'continuous-test-v1' or len(policy['migrations']) != 15:
    raise SystemExit('Expected the accepted fifteen-migration standing policy')
d['preflight']()
d['check_ci'](sys.argv[1])
d['check_gate_d_acceptance'](policy)
d['validate_configuration_approval'](policy, d['ETC'] / 'docker-compose.test.yml')
git = ['git','--git-dir',str(d['REPO'])]
tree = d['run'](*git,'rev-parse',sys.argv[1]+':'+d['MIGRATIONS_PATH'])
ids = d['appended_inventory'](git, tree, policy)
if ids != policy['migrations'] + ['20261204212325_AddWorksheetIntake']:
    raise SystemExit('Unexpected first upgrade inventory')
d['persist_policy'](path, dict(policy, mode='test-nullable-columns-v1'))
PY
exec 9>&- 8>&-
```

Keep the private staging directory for diagnostics. If setup is interrupted, inspect the installed helper, policy mode and journal under the same locks before proceeding. The new helper can still operate under the original policy.

## First release and subsequent releases

For the initial 15-to-16 deployment, use the existing successful protected-main push workflow. If its dispatcher already finished while the old policy was installed, rerun **Workshop CI** for that original push while its SHA is still the protected tip. The gates must already be enabled under the installation's standing authorization. A healthy journal for that SHA blocks replay. An interrupted attempt with an in-progress marker requires local recovery review before another deployment.

The helper builds both images, checks the compiled release inventory and generates a reference SQLite schema entirely in memory. Every appended Up operation must generate exactly one plain nullable INTEGER, REAL, TEXT or BLOB column addition. Custom SQL, defaults, indexes, table rebuilds, destructive operations, changed historical source/designer pairs, unpaired files and unknown operations fail closed. Down is never part of deployment. Changes outside this narrow policy need separate review. Application startup and the compiled release remain trusted protected-main code.

After the stopped-writer backup, an isolated restore under /var/tmp runs the built backend with no network or published ports and fresh disposable JWT material. Both scratch and live validation compare the target's schema and history, run SQLite integrity and foreign-key checks, compare pre-existing row values and inventory the uploaded files. The existing restore limit is 1 GiB of uploads. A nonconforming schema or a larger backup requires operator review.

Check the root-private healthy journal, before/after migration IDs, backup location, absence of in-progress and the new inventory/tree in continuous-policy.json. Future compatible releases use the same path. A failure leaves the journal and marker in place. Inspect the paired backup and running containers locally under the recovery procedure. Never remove the marker merely to retry, downgrade the schema or restore over live data automatically.
