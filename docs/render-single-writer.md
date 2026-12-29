# Render single-writer deployments

PRIME runs a local SQLite database and saves verified snapshots to PostgreSQL.
Only one process may restore, modify and snapshot that database at a time.
PostgreSQL session advisory lock `801241095` is the guard; never force-release
it from another session or terminate a database backend to make a rollout pass.

## Why a deploy can fail after a successful build

Render's normal rollout starts the replacement before stopping the old web
instance. The existing PRIME writer can therefore still own the PostgreSQL
lock. PRIME now retries lock acquisition for up to 120 seconds at startup,
without initializing the schema, restoring data or starting Discord until
the lock is obtained. The seed command remains fail-fast.

This handles temporary overlap during an actual shutdown, but cannot make
Render's zero-downtime rollout safe for this single-writer architecture if
the old instance remains alive until the replacement passes its health check.
A restart from Render is also a rollout. Do not fake readiness or allow
multiple writers.

## Safe rollout on this hosting plan

1. Keep automatic deployments disabled for the single-writer service.
2. Validate the target commit through CI and plan a short maintenance window.
3. Verify that no other PRIME host/service uses the same snapshot database.
4. Stop/suspend the currently running writer and check its shutdown logs.
   When possible, verify that the final snapshot completed before the
   process exited. Do not destroy the service, local data, or snapshot.
5. Resume/start the intended service and verify the running commit is the
   one you intended to deploy. If the platform resumes the previous commit,
   coordinate with the platform's release controls to start the new revision
   with no old writer running; do not repeatedly trigger overlapping deploys.
6. Verify the restored database, bot gateway, dashboard health and new
   snapshot logs before declaring the rollout successful.

If startup still reports a busy writer, identify the actual active service.
Do not reset the lock, set `PRIME_FIRST_BOOT=1`, seed over the remote
snapshot, or change the backup database URL as a workaround.

While running, loss of the dedicated PostgreSQL connection stops PRIME
instead of letting it continue as an unprotected writer. On a normal
shutdown, the bot closes before the final snapshot is saved and only then
does the PostgreSQL session close. An unexpected database connection loss
or forced termination can prevent the final snapshot; the previously
committed remote snapshot remains the recovery point.

Render rollout and health check documentation:
- https://render.com/docs/deploys#zero-downtime-deploys
- https://render.com/docs/health-checks
