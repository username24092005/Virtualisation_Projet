---
site: C
task_id: site-c-preview-garage-reported
step: 5
status: completed
next_task: backend-contract-and-prerequisites
artifact_path: SITE_C_SitePreviewAndGarageReported.md
pushed: true
---

# Site C — all-site HTML previews and Garage reported functional

## Mental model & goal

The project now has two separate prerequisite layers reported working:

1. **Static HTML previews** on the workers. These prove the worker/web/tunnel path,
   not application persistence or HA.
2. **Garage object storage** across the infra VMs. This removes the storage blocker
   for future file uploads, but it does not by itself make the To-Do app functional.

The next increment is therefore **increment 6: the real To-Do application**, starting
with `backend-contract-and-prerequisites`. Do not treat three independent Nginx
previews as one HA application.

## Context & current state

User report on 2026-12-04: “the Site Part is functional on all Sites” and “the Garage
is functional on all sites.” This handoff records that as **user-reported status**.
The Arena sandbox did not directly verify the lab VMs in this turn.

| Layer | Reported state | What still needs evidence before production acceptance |
|---|---|---|
| HTML preview A/B/C | Functional | HTTP 200 from each worker, correct site label, non-root/read-only inspect, Windows tunnel URL |
| Garage A/B/C | Functional | `garage status`, `garage layout show`, bucket/key permissions, cross-site S3 read/write |
| Galera | Previously verified 3-node cluster | Recheck health and limited `appuser` before backend integration |
| Swarm/network | Preserved | No new Swarm, no firewall flush, no Galera bootstrap |
| Backend | Not implemented | Team contract, schema decision, server-rendered HTML CRUD |
| Traefik/HTTPS/shared Swarm app | Not implemented | Deploy after backend contract and prerequisite checks |

Existing contracts to preserve:

- Site C worker: `172.16.3.12`, preview container `todo-html-c`, preview port `8080`,
  suggested Windows local tunnel port `18082`.
- Site C gateway: `172.16.3.1`.
- Garage S3 endpoints: `http://172.16.2.10:3900`, `http://172.16.1.10:3900`,
  `http://172.16.3.10:3900`; region `garage`; bucket `todo-files`; key name
  `todo-app-key` if the earlier runbook was followed.
- Galera SQL endpoints: `172.16.2.11:3306`, `172.16.1.11:3306`, `172.16.3.11:3306`;
  database `notes_app`; limited app account `appuser` if created.
- Presentation constraint: **no CSS and no JavaScript** unless the team explicitly
  changes that requirement.

## Commands & workflow

No new deployment commands were executed by the agent in this turn. The following are
the recommended evidence checks before backend implementation. Run them only on the
named VM/terminal and paste non-secret output back.

### 1. Site C worker preview evidence — worker-c Ubuntu shell

```bash
hostname
ip -4 -br address
sudo docker ps --filter name=todo-html-c
curl --fail --show-error --connect-timeout 5 -I http://172.16.3.12:8080/
curl --fail --show-error http://172.16.3.12:8080/ | grep -F 'Site C - worker-c'
sudo docker inspect todo-html-c \
  --format 'user={{.Config.User}} readonly={{.HostConfig.ReadonlyRootfs}}'
```

Expected: HTTP 200, correct Site C label, `user=101:101 readonly=true` if the Site A
preview script was used.

### 2. Site C gateway path evidence — gw-c Ubuntu shell

```bash
whoami
ip -4 -br address
curl --fail --show-error --connect-timeout 5 -I http://172.16.3.12:8080/
```

Expected: HTTP 200 from the gateway to the worker. Do not change firewall rules.

### 3. Windows tunnel evidence — Windows PowerShell

Use the gateway endpoint that actually works for Site C. Keep the tunnel window open.

```powershell
curl.exe --fail --show-error --max-time 10 -I http://127.0.0.1:18082/
```

Expected: HTTP 200. Browser URL: `http://127.0.0.1:18082/`.

### 4. Garage evidence — infra-c Ubuntu shell

```bash
sudo docker exec garage /garage status
sudo docker exec garage /garage layout show
sudo docker exec garage /garage bucket info todo-files
```

Expected: three healthy nodes, zones a/b/c, applied layout with replication factor 3,
and the app bucket visible. Do not paste secret keys.

### 5. Galera/appuser prerequisite — manager-c Ubuntu shell

Use the real app password privately; do not commit or paste it.

```bash
sudo docker exec galera mariadb -uroot -p"$ROOT_PW" \
  -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"

sudo docker exec galera mariadb -uappuser -p"$APP_PW" -h 172.16.3.11 --protocol=TCP \
  -e "SELECT COUNT(*) FROM notes_app.notes; SHOW DATABASES;"
```

Expected: cluster size 3, `Primary`, `Synced`, `ON`; `appuser` can read `notes_app`
and sees only permitted databases. If `appuser` does not exist, create/verify it using
the Garage runbook step 0 before backend integration.

### 6. Repository workflow executed by the agent

```bash
git status --short
git branch --show-current
git fetch --unshallow origin --quiet
git merge --no-edit origin/main
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
git diff --check
git add docs/ROADMAP.md Context_General.md README.md SITE_C_GarageCluster.md SITE_C_SitePreviewAndGarageReported.md
git commit -m "Record reported all-site preview and Garage milestone; set backend contract as next task"
git push origin arena/fa190166-virtualisation-projet
```

## Code & artifacts

| Path | Purpose |
|---|---|
| `SITE_C_SitePreviewAndGarageReported.md` | This milestone handoff and next-task brief |
| `docs/ROADMAP.md` | Updated increment statuses and next task |
| `Context_General.md` | Updated whole-project state |
| `SITE_C_GarageCluster.md` | Historical Garage deployment runbook/handoff |
| `SITE_A_MultiSiteHtmlPreview.md` | Commands-first HTML preview package for A/B/C |
| `SITE_A_WorkerPreviewVerified.md` | Site A verified preview and backend-planning guidance |
| `app/frontend/index.html` | Current HTML-only preview source |
| `infra/frontend/deploy-preview.sh` | Static preview installer, not backend deployment |

## What is next

**Next task: `backend-contract-and-prerequisites`.**

Scope:

1. Agree the backend language/framework. Recommended default: **Python + Flask +
   Gunicorn**, server-rendered Jinja2 HTML forms, PyMySQL or MariaDB connector,
   boto3 for Garage only if uploads are in scope. This is a proposal, not yet team-approved.
2. Agree the HTML-only CRUD contract: list tasks, add task, complete/uncomplete task,
   delete task. Use normal HTML forms and POST/redirect/GET. No CSS/JS.
3. Agree identity/auth scope: pre-created users vs login/session vs no auth for the
   first internal prototype. Do not assume the existing `users` table has passwords.
4. Inspect and agree the actual DB schema. Existing DB is `notes_app` with `users`
   and `notes`. Decide whether `notes` becomes tasks or whether an additive `tasks`
   table/migration is needed. Never hardcode Galera auto-increment IDs.
5. Verify limited `appuser` access and Galera health before SQL integration.
6. Verify Garage bucket/key and cross-site object test before upload integration.
   DB-only backend work may proceed while upload evidence is collected.
7. Agree secret delivery: Swarm secrets or equivalent private runtime injection.
   No passwords/S3 keys in Git, stack files, image history, or chat.
8. Agree the first deployment target: temporary worker-only backend test, then a
   shared Swarm service behind Traefik with HTTPS and rolling update/rollback.

Acceptance criteria for the next task:

- [ ] Backend stack and owner agreed.
- [ ] HTML-only/no-JS constraint confirmed.
- [ ] CRUD and auth scope written down.
- [ ] Actual schema inspected and migration decision recorded.
- [ ] Galera health and `appuser` least privilege verified.
- [ ] Garage status/layout/bucket/cross-site object evidence recorded, or uploads
      explicitly deferred.
- [ ] Secret handling agreed; no secret committed.
- [ ] Exact implementation task and site owner recorded in a new handoff.

Immediate starting action: run the evidence checks above, then answer these five
questions as a team: stack, schema, auth, uploads in first backend yes/no, and who
implements the first backend image.
