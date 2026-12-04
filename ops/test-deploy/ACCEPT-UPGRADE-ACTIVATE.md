# TEST acceptance, one-time upgrade, and activation

This sequence starts with the completed same-image Gate C/D storage cutover.
Keep the existing operation lock, prior approvals, journals and backup pairs.
Both automatic gates stay disabled until step 4. Use the existing reviewed
private TEST configuration, with the current environment digest independently
verified. Never use a PROD/STAGING path, network, volume, or service for these
operations.

## 1. Accept cutover or record the historical gap

Review the previously approved scope. Look only in the private operator packet,
archived transcripts for the cutover window and the protected metadata records.
Use original before/after records, or complete dated audit records that cover
the comparison. Current uptime, current absence of separate PROD containers,
or incomplete retained Docker events cannot prove historical equality.

If equality remains unverified, record the search, window, scope, missing
fields, current read-only isolation evidence, and residual risk. The authorized
decision-maker may explicitly accept that single incident using
`protected-disposition.template.json`. Bind the exact original Gate D cutover
approval SHA-256, current TEST IDs, fresh acceptance approval ID and a fresh UTC
window. Save the disposition and current protected evidence as root-private
files and record each digest. Leave `prod_metadata_unchanged` false in the
acceptance evidence. The revised Gate D records
`historical-equality-unverified` in the accepted-authority marker.
If the decision-maker declines or the current isolation checks fail, stop.

In the new `accept` approval, bind the reviewed acceptance evidence and the
disposition path and hash. Carry forward reviewed model/history references.
Update the environment reference to its verified current hash rather than
editing an original approval. Bind the real TEST IDs, smoke and database
checks, validation-write findings and operator authority. Use a fresh UTC
approval window. The acceptance command still checks health and runs the
old, pinned installed helper and strict preflight, so leave those installed
through this step.

Stage reviewed `gate-c.py`, `gate-d.py` and `test-operator.sh` in a new
root-owned `0700` directory at `/root/carservice-test-preparation`. Verify
the package manifest before staging. Save the fresh root-owned `0600`
approval at `/etc/carservice-test-deploy/gate-d-accept-approved.json`. Ensure
the GitHub gate is unset or false. At the authorized root console:

```sh
bash /root/carservice-test-preparation/test-operator.sh status
bash /root/carservice-test-preparation/test-operator.sh accept "$reviewed_accept_sha256"
```

The existing interactive token is `APPROVE-GATE-D-ACCEPT`. This step does not
reopen ingress. Retain the private `gate-d/accepted-authority.json` and its
SHA-256.

## 2. Stage the reviewed 14 → 15 upgrade with the gates closed

Review the combined PR and require Workshop CI green for the **push run on the
exact current protected main revision** before selecting the upgrade revision.
Compare its first 14 migration IDs with the actual ordered TEST history. The
only added migration allowed by this entry point is
`20261110110646_AddWorksheetVisitAndCompanySnapshot`.

After acceptance, verify the release helper's bytes against the reviewed
repository and stage it and the exact forced SSH gate described in
[MAIN-ACTIVATION.md](MAIN-ACTIVATION.md). Keep the existing pinned preflight,
storage helper, frozen TEST Compose and approved baseline/environment.
Replace the installed deploy helper only within this approved staging step.
Keep the forced SSH sudo rule limited to **no arguments**. The manual upgrade
is a different invocation requiring an authorized root terminal, an explicit
operation flag, and a separate approval digest.

Confirm TEST ingress closure, custody, recovery capacity and no competing
writers/automation. Review incident recovery and record it as a private
fingerprinted reference. Review the upload restore limit. Populate
`upgrade-14-to-15-approved.template.json` with actual hashes, the accepted
TEST IDs, reviewed UTC window, exact main SHA, 14-ID baseline and 15-ID target.
Save as root-owned `0600`
`/etc/carservice-test-deploy/upgrade-14-to-15-approved.json`. The console-only
command requires separate maintenance authorization:

```sh
bash /root/carservice-test-preparation/test-operator.sh upgrade "$reviewed_main_sha" "$reviewed_upgrade_sha256"
```

The helper takes the existing Gate C/D operation lock and deployment lock. It
builds the exact reviewed release, revalidates the protected tip and accepted
identities, stops only the two TEST containers, verifies the 14-ID history,
takes a paired database/upload backup, restores it into fresh private scratch
and verifies the restored history before backend startup. Backend startup
applies EF migrations. The helper verifies the new history, integrity, foreign
keys, existing table counts and upload inventory before starting the frontend
and checking exact image IDs, health and HTTP smoke. Ingress remains under
operator custody. Review the private journal, backup and smoke, and verify
authenticated TEST workflows and preserved data before accepting this release.

## 3. Recover only under a separate incident decision

On refusal or interruption, retain the in-progress marker, both image IDs and
tags, the private journal, the paired backup and the failed source. Establish
which writer started and whether any writes must be retained. No EF Down,
automatic rollback, old-layout restart, or restore over live source is
permitted. For an approved pre-write backup recovery, re-verify the backup
pair and restore it into fresh isolated TEST paths. Verify the 14-ID history,
integrity, foreign keys, uploads and UID/GID before accepting a separately
reviewed temporary Compose model tied only to those paths and the two exact
previous TEST images. If required writes exist or are uncertain, preserve them
and use separately approved forward repair. Review recovery and establish
healthy TEST before any journal disposition or reopening. Keep both gates
closed throughout.

## 4. Authorize standing TEST deployment

After accepting the 15-migration release, follow [MAIN-ACTIVATION.md](MAIN-ACTIVATION.md).
Bind the verified live 15 IDs, matching reviewed main migration tree, accepted
Gate D record and current configuration fingerprints in the root-owned standing
policy. Require protected `main`, exact push CI, a main-only `isolated-test`
environment, verified host key and restricted SSH identity. Review the recovery
readiness and closed-gate denials. Explicit authorization is required before
removing a per-run isolated TEST reviewer requirement or opening both gates.

Once separately approved, the operator creates the root-owned server
`actions-enabled` marker and sets repository `TEST_DEPLOY_ENABLED=true`
through the authorized administration channel. Observe the first eligible
push CI and deployment. The upgrade journal already records the migrated
revision as healthy, so a replay of that revision must refuse. Later current
protected `main` revisions with matching migration history and green CI can
deploy without a new manual confirmation. PROD promotion stays manual.
