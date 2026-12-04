# TEST migration reconciliation

The application files come from the reviewed TEST promotion lineage at
`7233933b299d9860ff06283e7557b509f4612661`. This includes the workshop-session
authentication, its privacy-safe request logging, worksheet visit data and
company snapshot logic, the matching worksheet UI/print changes, and the
profile-image authorization fix. Deployment workflows and server configuration
are outside this application promotion.

`8b6b7ad11b5182d7508deae1c2683a95136d8d2c` is the identified TEST source and
ends at `20261109094536_AddWorkshopSessions`. The first 14 migration bodies
and designers match that revision. The additional migration is
`20261110110646_AddWorksheetVisitAndCompanySnapshot`; its designer and the
current model snapshot accompany the corresponding application code.

The fifteenth migration adds worksheet visit fields and company history.
It preserves existing worksheet values, IDs and relationships. Existing
worksheets without sufficient audit provenance remain
`HistoricalUnavailable`. An audited open draft can capture company details
on completion, after which the snapshot is immutable. It does not backfill
historical company details from current settings. The migration deliberately
refuses `Down`; rollback requires a verified pre-migration backup and a
separately approved recovery decision that accounts for subsequent writes.

## Validation and release boundary

The regression suite migrates an empty SQLite database through all 15
migrations and checks that the runtime model matches its snapshot. It also
builds a fictional 14-migration database, takes a SQLite backup, and upgrades
only that copy. It compares all prior migration IDs and product versions and
previously populated business columns, including users and sessions. It checks
integrity, foreign keys, historical worksheet classification, immutability and
repeat startup.

The 15-migration source cannot go through PR #22's automatic release route
while live TEST has the accepted 14-migration history. With both gates closed,
complete Gate D acceptance and separately review the first 14 → 15 TEST
release using the actual ordered migration inventory, verified backup and
recovery plan, and the exact successful protected-main CI revision. After
the release is accepted, bind the verified 15-migration history and matching
migration tree in the standing TEST policy before authorizing activation.
