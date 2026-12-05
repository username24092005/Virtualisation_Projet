---
site: C
task_id: absolute-start-stop-guide
step: 6
status: in_progress
next_task: fix-db-credential-mismatch
artifact_path: SITE_C_AbsoluteStartStopGuide.md
pushed: true
---

# Site C — absolute start / run / shut-down guide for the whole project

## Mental model & goal

The shared Swarm/Traefik app is now deployed live and reachable at
`https://todo.cluster.lan/` from the Ubuntu host. The user asked for **one absolute
guide** that explains how to start the entire platform and how to shut it down properly,
with all the necessary backend commands **for each site** — Galera, Garage, the
backend/Swarm/Traefik, the gateways, and the client. This task delivers that master guide
and commits the live-verified Traefik fixes so the repo matches what is actually running.

The platform has three layers that must start in order and stop in reverse:

```text
START:  gateways → infra (Garage) → managers (Galera) → workers (Swarm app+Traefik)
        then Galera bootstrap (only on full cold start), NAT re-add, client verify.
STOP:   workers → Galera one-at-a-time (manager-c LAST) → Garage → managers/infra/gw.
```

The single most important rule: **Galera is stopped one node at a time, manager-c last**,
so it records `safe_to_bootstrap: 1` and is the safe bootstrap node on the next cold
start. Never bootstrap two Galera nodes (split-brain). Never `nft flush ruleset`.

## What was delivered

- **New master guide:** [docs/runbooks/00-absolute-guide.md](docs/runbooks/00-absolute-guide.md)
  - Part 1: architecture + the REAL node names (Site B = `manager`/`worker`).
  - Part 2: cold start (VM order, Galera full-cluster bootstrap, Garage/Swarm auto-recover,
    gateway NAT re-add, client verify).
  - Part 3: graceful shutdown (reverse order, Galera manager-c last, `safe_to_bootstrap`).
  - Part 4: per-site quick reference (Site A/B/C × Galera/Garage/backend/gateway).
  - Part 5: build the backend image on every worker.
  - Part 6: shared deploy from manager-c (preflight, labels, secrets/config, deploy).
  - Part 7: fix the DB credential mismatch (the HTTP 503).
  - Part 8: gateway NAT runtime + boot persistence (safe oneshot, no flush).
  - Part 9: Ubuntu client setup (system trust + `/etc/hosts`, browser trust).
  - Part 10: verification checklist; Part 11: troubleshooting; Part 12: restart scenarios.
- **Committed the live-verified Traefik fixes** (previously only on manager-c, uncommitted):
  - `infra/backend/traefik-dynamic.yaml` now defines the FILE-provider router
    `http.routers.todo` (`Host(`todo.cluster.lan`)`, entryPoint websecure, `tls: {}`) and
    service `http.services.todo` → `http://todo_app:8000`, alongside the TLS block.
  - `infra/backend/stack.yaml` removed `--providers.swarm*` and the
    `/var/run/docker.sock` mount; renamed the config to **`traefik_dynamic_v2`**.
- **Corrected both 07 runbooks** to match reality: `traefik_dynamic_v2`, Site B node names
  `worker`/`manager`, FILE-provider note, concrete per-gateway DNAT blocks, and Ubuntu
  client blocks (Windows kept optional).
- **Doc links updated:** README, docs/ROADMAP.md, Context_General.md now point at the
  absolute guide and record the live-deployed state.

## Why the Traefik fix was needed (beginner explanation)

Traefik can learn about backends from Docker ("providers"). The **Swarm provider** asks a
Swarm **manager** for the service list. But Traefik runs on **workers**, which are not
managers, so it logged "This node is not a swarm manager" and created **no router** →
HTTPS returned **404**. The fix is the **FILE provider**: we write the router and backend
URL directly in `traefik-dynamic.yaml`. The backend URL `http://todo_app:8000` uses Swarm's
built-in DNS name `todo_app`, which load-balances across the three app replicas. No Docker
socket is needed. Because Swarm configs are immutable, the corrected file was published
under a new name `traefik_dynamic_v2` and the stack updated to reference it.

## Live state this guide reflects (user-executed, 2026-12-05)

| Item | State |
|---|---|
| `todo_app` | 3/3, `backend:6242ad2`, one replica per worker |
| `todo_traefik` | 3/3, `traefik:v3.8.0`, global on workers, FILE provider |
| Swarm config | `traefik_dynamic_v2` (old `traefik_dynamic` still exists, unused) |
| Secrets | `db_password`, `secret_key`, `todo_tls_cert`, `todo_tls_key` |
| worker-c local | `curl -k https://todo.cluster.lan/healthz` → `ok`; HTTP 308 → HTTPS |
| gw-c NAT | runtime `ip todo_dnat` table, 80/443 → 172.16.3.12 (not persistent) |
| Ubuntu host | CA trusted, `todo.cluster.lan` → 192.168.0.203, `/healthz` → `ok` |
| Browser | reaches the app but shows **Error 503** (DB credential mismatch) |
| Galera | container `galera` on managers, DB `app`, `appuser@172.16.%` |
| Garage | container `garage` on infras, 3 healthy zones a/b/c, bucket `todo-files` |

## The remaining gap and its fix (do NOT block the guide on it)

The app returns **503** because the Galera `appuser` password does not equal the
`db_password` Swarm secret (value `APP_MY_APP`). `/healthz` returns `ok` because it never
touches the DB. Fix (absolute guide Part 7), on **manager-c** after reading the secret on
worker-c:

```bash
sudo docker exec galera mariadb -uroot -p -e "ALTER USER 'appuser'@'172.16.%' IDENTIFIED BY 'SECRET_VALUE'; GRANT SELECT, INSERT, UPDATE, DELETE ON app.* TO 'appuser'@'172.16.%'; FLUSH PRIVILEGES;"
```

No redeploy is needed — the app opens a DB connection per request. Then reload
`https://todo.cluster.lan/`.

## Verification (offline, in the repo)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

The suite includes `bash -n` syntax checks for every bash block in both 07 runbooks and
the absolute guide, plus checks that the stack uses the FILE provider (no Swarm provider,
no Docker socket) and config `traefik_dynamic_v2`, and that the dynamic file defines the
`todo` router/service.

## Hard rules preserved

No Swarm init/join, no Galera bootstrap except the documented full-cold-start procedure,
no `nft flush ruleset`, no firewall flush, secrets out of Git, SSH preserved. The guide
does not require access to worker-a or the Site B worker (their local checks are optional).

## Next task

`fix-db-credential-mismatch`: run absolute guide Part 7 on manager-c, confirm the app
renders the task list (no 503), then make gw NAT persistent (Part 8.2) and capture HA
evidence. Uploads remain deferred.
