---
site: C
task_id: swarm-traefik-shared-app
step: 6
status: in_progress
next_task: swarm-traefik-deploy-and-verify
artifact_path: SITE_C_SwarmTraefikContract.md
pushed: true
---

# Site C — shared Swarm + Traefik contract locked; HA backend code added

## Mental model & goal

The temporary per-worker backends are reported successful on A/B/C. This task turns them
into **one shared highly available Swarm service** behind Traefik with HTTPS. The team
contract is now locked (below). The backend code was extended for HA (multi-manager DB
failover + Swarm-secret files), and the Swarm stack + mini-CA runbook were added. Nothing
has been deployed to the lab from the Arena sandbox yet.

## Locked contract (user-approved)

| Decision | Value |
|---|---|
| Hostname | `todo.cluster.lan` — **single URL** `https://todo.cluster.lan/` |
| TLS | Mini CA + one signed certificate; import the CA once per client (internal PKI) |
| Image distribution | Build the same `backend:<commit>` tag on **every** worker (no registry) |
| Image tag style | commit hash, e.g. `backend:f36708d` — not `pr6` |
| DB failover | `DB_HOSTS=172.16.2.11,172.16.1.11,172.16.3.11` (approved) |
| Replica placement | one app replica per worker/site via `node.labels.site` (approved) |
| Secrets | Swarm secrets `db_password`, `secret_key`, `todo_tls_cert`, `todo_tls_key` |
| Ingress | Gateway NAT forwards 443 → local worker Traefik; single URL, no port |

Note on the single URL: the user chose gateway NAT (Option 2) but with **one** hostname
`todo.cluster.lan` rather than per-site `a.todo.lan`/`b.todo.lan`/`c.todo.lan`. A single
client hosts entry points at one gateway (start with gw-c). URL-level failover across
sites requires DNS with multiple A records and is deferred to the real-WAN increment.

Note on the image tag: `f36708d` was the pre-failover commit. Because this task adds DB
failover + secret-file support, the built tag is the **new** commit hash. The runbook tags
`backend:<commit>` from the commit actually built and updates the stack to match — same
idea as `backend:f36708d`, just the current hash.

## What was implemented in the repo

### Backend HA readiness (`app/backend/`)

- `db.py`:
  - `DB_HOSTS` comma-separated list; falls back to `DB_HOST`, then to the three managers.
  - `_connect()` tries each manager in order until one succeeds (site-loss failover).
  - `read_secret()` reads `DB_PASSWORD` from env **or** a Swarm-secret file
    (`DB_PASSWORD_FILE`, default `/run/secrets/db_password`). Keeps secrets out of
    `docker inspect` env / Git / stack files (audit S3).
- `app.py`: `SECRET_KEY` from env **or** Swarm-secret file (`SECRET_KEY_FILE`, default
  `/run/secrets/secret_key`). One shared secret across replicas keeps sessions valid.
- Backward compatible: single `DB_HOST` and env secrets still work.

### Swarm stack (`infra/backend/`)

- `stack.yaml`:
  - Overlay network `todo-net`, MTU 1200 (Tailscale).
  - `traefik` service: `traefik:v3.8.0` (latest release confirmed via GitHub), global on
    workers, host-mode ports 80/443, HTTP→HTTPS permanent redirect, Swarm provider,
    TLS via file provider, dashboard disabled.
  - `app` service: `backend:DEPLOY_TAG` (placeholder replaced with the built commit tag),
    3 replicas, `max_replicas_per_node: 1`, spread by `node.labels.site`, `/healthz`
    health check, start-first rolling update with `failure_action: rollback`, Swarm
    secrets, Traefik router `Host(`todo.cluster.lan`)` on websecure.
- `traefik-dynamic.yaml`: TLS cert/key from Swarm secrets; default certificate.

### Commands-only runbooks

- `docs/runbooks/07-swarm-traefik-commands.md`: preflight → site labels → mini CA →
  secrets/config → build on every worker → deploy → HTTPS/redirect verify → client CA +
  hosts → gateway NAT (preflight-first) → rolling update/rollback → optional cleanup.
- `docs/runbooks/07-swarm-traefik-per-site-commands.md`: the same deployment grouped by
  site/machine (shared manager-c parts, Site A/B/C worker build, per-site gateway and
  Windows verification, rolling update/rollback, optional cleanup).

## Offline verification executed by the agent

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Result:

```text
Ran 29 tests
OK
```

New tests cover: host failover order, all-hosts-fail error, `DB_HOSTS` parsing/trimming,
single-`DB_HOST` compatibility, DB password from secret file, SECRET_KEY from secret file.
Existing route/HTML-only/ownership/SQL tests still pass. No lab VM commands were run and
no live Galera/Swarm connection was made from the sandbox.

## Immediate next command step — manager-c (read-only preflight)

Run on **manager-c**. Do not create services or change networks yet.

```bash
hostname
sudo docker node ls
sudo docker service ls
sudo docker network ls
sudo docker secret ls
sudo docker config ls
sudo docker node inspect worker-a worker-b worker-c \
  --format '{{.Description.Hostname}} role={{.Spec.Role}} availability={{.Spec.Availability}} labels={{.Spec.Labels}}'
sudo docker network ls --filter driver=overlay --format '{{.Name}}' | while read -r net; do
  echo "--- overlay network: $net"
  sudo docker network inspect "$net" --format 'options={{json .Options}}'
done
```

Expected: 3 managers + 3 workers Ready; no conflicting `todo` stack; note whether workers
already have `site` labels and the overlay MTU. Paste the output, then proceed to Part 1
(site labels) in the runbook.

## Acceptance checklist for this task

- [x] Contract locked: hostname, mini CA, per-worker image tag, DB failover, placement,
      secrets, single-URL gateway NAT.
- [x] Backend multi-manager `DB_HOSTS` failover implemented + tested.
- [x] Swarm-secret file reading for `DB_PASSWORD` and `SECRET_KEY` implemented + tested.
- [x] Swarm stack (Traefik + app) and Traefik TLS dynamic config created.
- [x] Mini-CA + deploy commands-only runbook created.
- [ ] manager-c Swarm preflight output captured.
- [ ] Workers labeled site=a/b/c.
- [ ] Mini CA + signed cert generated; CA imported on clients.
- [ ] Swarm secrets + config created (no secret values in Git/chat).
- [ ] `backend:<commit>` built on every worker; traefik pulled.
- [ ] Stack deployed; 3 app replicas one per site; Traefik global.
- [ ] HTTPS 200 with lab CA; HTTP→HTTPS redirect; `/healthz` ok.
- [ ] Single URL `https://todo.cluster.lan/` works through gateway NAT.
- [ ] Rolling update + rollback demonstrated.
- [ ] New handoff records live evidence and next increment 7 task.

## What is next

**Next task: `swarm-traefik-deploy-and-verify`.** Execute runbook 07 parts in order,
starting with the preflight above, verifying each pasted output before the next part.
After the shared app is verified, increment 7 (Prometheus + Grafana, alerts, KPIs) begins.
