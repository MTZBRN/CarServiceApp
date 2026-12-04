# Worksheet intake and printing

The editor saves intake, damage, requested work, estimates and handover observations with the worksheet version. The print preview reads the saved worksheet. Pending company details come from settings. Captured details and the historical-unavailable state follow the existing company history rules.

Migration `20261204212325_AddWorksheetIntake` adds a nullable SQLite TEXT column, `ServiceJobs.Intake`, containing the typed intake record serialized as JSON. Existing rows retain NULL. Updates from older clients that omit the intake object preserve its stored value. An explicit null clears it. Monetary estimates use whole net HUF. Cost attachments sum saved customer prices and labor. Catalog selections use gross unit prices. Manual entries and labor have no recorded tax basis.

The automatic TEST policy authorizes migrations 1–15. Applying migration 16 to TEST requires a separately approved upgrade. Rolling back migration 16 removes the intake column and its saved values.

The existing Hungarian declaration remains subject to workshop and legal review, including the references to policies, customer-supplied materials, the collection period, storage charges and road tests. Handover provides signature and observation space. The worksheet records neither identity-card numbers nor photographs.
