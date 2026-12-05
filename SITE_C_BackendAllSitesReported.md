---
site: C
task_id: backend-live-prereq-and-worker-test
step: 6
status: completed
next_task: swarm-traefik-shared-app
artifact_path: SITE_C_BackendAllSitesReported.md
pushed: true
---

# Site C — all-site temporary backend reported successful; next shared Swarm/Traefik

## Mental model & goal

The temporary worker backend test is now reported successful on all three sites:

```text
Site C: success, all backend functionalities working
Site A: reported success
Site B: reported success
```

This proves the **per-site temporary backend path**: worker container → local Galera
manager → HTML-only task CRUD. It does **not** yet prove one shared highly available
application across sites. The temporary containers are still independent per-worker
tests, like the earlier static previews.

The next step is the final part of **increment 6**: deploy the app as a shared Docker
Swarm service behind Traefik, with HTTPS, HTTP→HTTPS redirect, health checks, rolling
update/rollback, and private secrets. Increment 7 (observability) comes after that.

This handoff records the milestone as **user-reported**, not sandbox-verified.

## What the reported success means

The user reports that all backend functionalities work on Site C, and Sites A/B also
reported success. Based on the implemented backend and smoke test, that normally means:

- `/healthz` returns `ok`.
- alice/bob selection works.
- create/list/toggle/delete tasks work.
- bob cannot toggle/delete alice's tasks.
- tasks persist in Galera `app.notes`.
- the temporary worker container can reach its configured Galera manager over TCP.

Still collect explicit evidence before final HA acceptance:

| Site | Evidence to capture |
|---|---|
| A | worker-a container running, healthz ok, smoke PASS, browser CRUD, Galera row visible on another manager |
| B | worker-b container running, healthz ok, smoke PASS, browser CRUD, Galera row visible on another manager |
| C | worker-c container running, healthz ok, smoke PASS, browser CRUD, Galera row visible on another manager |

## Evidence commands — optional capture per site

### worker-a / worker-b / worker-c

Run on the matching worker:

```bash
hostname
sudo docker ps --filter name=todo-backend-dev
curl --fail --show-error --connect-timeout 5 http://127.0.0.1:8081/healthz
sudo docker exec todo-backend-dev python smoke.py
```

Expected:

```text
ok
PASS: health, select, create, list, toggle, ownership, delete
```

### manager-a / manager-b / manager-c

Run on any one manager to check replication of a task created through another site.
Use the real app password privately; do not paste it.

```bash
read -rsp 'appuser password (input hidden): ' APP_PW; echo
sudo docker exec galera mariadb -uappuser -p"$APP_PW" -h 172.16.3.11 --protocol=TCP \
  -e "SELECT id, user_id, title, done, created_at FROM app.notes ORDER BY id DESC LIMIT 5;"
unset APP_PW
```

Use the local manager IP for the site you are on:

```text
manager-a: 172.16.2.11
manager-b: 172.16.1.11
manager-c: 172.16.3.11
```

Expected: recent tasks visible across managers. Galera IDs are not sequential across
nodes; do not assume 1,2,3.

## Next task: `swarm-traefik-shared-app`

Goal: replace the three independent temporary backend containers with one shared Swarm
service, routed by Traefik, while preserving the existing Swarm, network, Galera, and
Garage configuration.

### Scope

1. **Swarm/Traefik preflight and contract**
   - Confirm Swarm nodes/services/networks/secrets.
   - Confirm worker labels or add site labels if missing.
   - Confirm ports 80/443 are free on workers for Traefik.
   - Agree hostname, TLS approach, image distribution, replica placement, secrets, and
     database failover behavior.

2. **Backend HA readiness**
   - Current backend uses one `DB_HOST`. For whole-site loss, a shared Swarm service
     should not depend on a single manager IP.
   - Recommended next code change: support `DB_HOSTS` as a comma-separated list of
     Galera manager IPs and try them in order, while keeping `DB_HOST` compatibility.
   - Use one shared `SECRET_KEY` across replicas so sessions work across replicas.
   - Keep HTML-only/no CSS/JS and ownership-scoped SQL.

3. **Image distribution**
   - Decide one of:
     - local private registry reachable by all workers, or
     - build the same image tag on every worker before Swarm deployment.
   - Do not assume Docker Hub access from the lab VMs.

4. **Swarm stack**
   - Overlay network with MTU ≈ 1200 while on Tailscale.
   - Traefik service on workers, ports 80/443.
   - App service with 3 replicas, one per worker/site if placement labels allow.
   - Swarm secrets for `DB_PASSWORD` and `SECRET_KEY`; no secrets in Git/stack files.
   - Non-root app container, health check using `/healthz`.
   - HTTPS and HTTP→HTTPS redirect for audit S6.

5. **Verification**
   - Shared URL works through Traefik.
   - CRUD works and replicates in Galera.
   - Kill one app replica: Swarm replaces it.
   - Rolling update to a new image tag and rollback if broken.
   - Basic site-loss smoke test before the full HA campaign.

### Immediate next command block — manager-c Swarm preflight

Run on **manager-c**. This is read-only. Do not create services or change networks yet.

```bash
hostname

sudo docker node ls

sudo docker service ls

sudo docker network ls

sudo docker secret ls

sudo docker node inspect worker-a worker-b worker-c \
  --format '{{.Description.Hostname}} role={{.Spec.Role}} availability={{.Spec.Availability}} labels={{.Spec.Labels}}'

sudo docker network ls --filter driver=overlay --format '{{.Name}}' | while read -r net; do
  echo "--- overlay network: $net"
  sudo docker network inspect "$net" --format 'options={{json .Options}}'
done
```

Expected:

- 3 managers and 3 workers Ready.
- No conflicting app/Traefik service already using the intended names/ports.
- Overlay network options show MTU around 1200 if previously configured.
- Worker site labels may be missing; if so, the next step will add labels safely.

Paste the output before creating the Swarm stack.

## Team decisions needed before stack deployment

1. **Hostname:** for example `todo.cluster.lan` or `app.cluster.lan`.
2. **TLS:** self-signed lab CA / mkcert-style cert for `.lan`, since public Let's Encrypt
   will not validate internal `.lan` names.
3. **Image distribution:** local registry vs build on each worker.
4. **DB failover:** approve `DB_HOSTS=172.16.2.11,172.16.1.11,172.16.3.11` behavior.
5. **Replica placement:** one app replica per worker/site using node labels.
6. **Secrets:** create Swarm secrets privately; never commit or paste real values.
7. **Ingress path:** gateway NAT/port-forward to worker Traefik, or Windows tunnel for
   lab verification first.

## Acceptance checklist for the next task

- [ ] Swarm preflight output captured.
- [ ] Hostname/TLS/image/DB-failover/placement/secrets decisions recorded.
- [ ] Backend supports multi-manager DB failover or an equivalent HA DB endpoint.
- [ ] Shared `SECRET_KEY` delivered as a Swarm secret.
- [ ] Traefik + app stack deployed without recreating Swarm or changing Galera/Garage.
- [ ] HTTP→HTTPS redirect works.
- [ ] App health check passes.
- [ ] CRUD works through the shared Traefik URL.
- [ ] Replica kill/replacement works.
- [ ] Rolling update and rollback demonstrated.
- [ ] New `SITE_C_*.md` handoff records evidence and next increment 7 task.

## What is next after increment 6

Once the shared Swarm/Traefik app is verified:

```text
Increment 7: Prometheus + Grafana, alerts, KPI dashboards
Increment 8: backups and restore drill
Increment 9: security hardening / audit
Increment 10: HA scenario campaign + real Wi-Fi static-route WAN switch
```
