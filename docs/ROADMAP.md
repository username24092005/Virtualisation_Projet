# Project roadmap — 3-site high-availability virtualisation

Sites: **A** = 172.16.2.0/24, **B** = 172.16.1.0/24, **C** = 172.16.3.0/24 (you).
Per site: `gw` (.1), `infra` (.10), `manager` (.11), `worker` (.12).
Dev WAN = Tailscale subnet routers on the 3 gws. Final WAN = shared Wi-Fi + static routes (to redo before evaluation).

## Increments

| # | Increment | Status |
|---|-----------|--------|
| 0 | 4 VMs per site, Ubuntu Server, LAN addressing | ✅ done |
| 1 | Inter-site network: routing, NAT (no masquerade between sites), nftables firewalls | ✅ done (via Tailscale in dev) |
| 2 | DNS: bind9 primary infra-a, secondaries infra-b/c, zone `cluster.lan`, zone transfers | ✅ done |
| 3 | Docker Swarm: 3 managers + 3 workers, overlay network tested | ✅ done |
| 4 | Galera: 3× MariaDB 11.4 (Docker, host network) on managers, `cluster-lan`, size 3 / Primary / Synced; earlier test DB `notes_app`, real application DB `app` | ✅ done — `appuser` grants verified; all-site backend success user-reported |
| 5 | **Garage: 3-node S3 object storage on the infra VMs, zones a/b/c, replication factor 3** | ✅ user-reported functional on A/B/C — evidence checklist: [SITE_C_SitePreviewAndGarageReported.md](../SITE_C_SitePreviewAndGarageReported.md) |
| 6 | Traefik + To-Do app as a Swarm stack on the workers (HTTPS, HTTP→HTTPS redirect, rolling update/rollback) | 🟡 **deployed live** — `todo_app` 3/3 + `todo_traefik` 3/3; Traefik FILE-provider fix applied (workers can't use the Swarm provider); HTTPS + `/healthz` ok from the Ubuntu host via gw-c NAT. Remaining: DB credential mismatch (HTTP 503) — fix in [00-absolute-guide.md](runbooks/00-absolute-guide.md) Part 7; gw NAT persistence; uploads deferred |
| 7 | Observability: Prometheus + Grafana, alerts (MTTD), KPI dashboards (availability, p95, N+1 margin) | ⬜ |
| 8 | Backups: scheduled Galera dumps + restore procedure (scenario 5, RPO 5/15/30 min), Garage metadata snapshots | ⬜ |
| 9 | Security hardening for the audit: SSH keys only, rotate all `CHANGE_ME_*` passwords, non-root app containers, secrets out of Git/stack files, nmap surface check, Grafana admin password, Docker API unreachable | ⬜ |
| 10 | HA test campaign: scenarios 1–7 with RTO/RPO measurements, return-to-nominal checks; switch dev WAN → real Wi-Fi static routes; final report | ⬜ |

## Loose ends to close before / during increment 6

- [x] **Galera `appuser` grants on `app`** verified by user output (audit S7). TCP login is user-reported working via all-site backend success; explicit evidence capture still pending.
- [x] `app.notes` schema inspected; completion column exists as **`done`** (not `is_done`).
- [x] `alice`/`bob` existence and Galera health are user-reported sufficient for backend success on A/B/C; explicit evidence capture still pending.
- [ ] Collect Garage acceptance evidence before uploads: `garage status`, `layout show`, bucket/key, cross-site S3 object test.
- [ ] Collect all-site preview evidence: worker HTTP 200, site label, non-root/read-only, gateway/Windows tunnel.
- [ ] gw-a: make nftables rules persistent across reboot (noted in the team context).
- [ ] Keep a note of every Tailscale-specific setting to revert for the real WAN (increment 10).

## Conventions

- Working dirs on the VMs: `~/todo-galera` (managers), `~/todo-garage` (infra VMs).
- Secrets (`root_pw`, `rpc_secret`, S3 keys, `CHANGE_ME_*` passwords) **never** committed to Git (audit S3).
- All cluster traffic uses the LAN IPs `172.16.x.x`, never the Tailscale `100.x` addresses.
- Swarm overlay networks: MTU ≈ 1200 while on Tailscale.

## Site A preview milestone (2026-12-04)

- User verified `todo-html-a` on worker-a, HTTP 200 at `172.16.2.12:8080`, and
  Windows browser access at `http://127.0.0.1:18080/` through SSH forwarding.
- Direct Windows SSH to the worker timed out; exact route/filter cause was not
  established. Gateway tunnel access is a workaround, not final public ingress.
- Site A handoff: [SITE_A_WorkerPreviewVerified.md](../SITE_A_WorkerPreviewVerified.md).
- Commands-first version 2: [all-site HTML preview commands](../SITE_A_MultiSiteHtmlPreview.md)
  and `infra/frontend/deploy-preview.sh a|b|c`. These independent previews are not
  a shared HA application.

## All-site preview + Garage milestone (2026-12-04, user-reported)

- User reports the HTML preview is functional on Sites A, B, and C, and Garage is
  functional on all sites. See [SITE_C_SitePreviewAndGarageReported.md](../SITE_C_SitePreviewAndGarageReported.md).
- This is a reported milestone, not sandbox-verified lab evidence. Collect the
  checklist outputs before production/HA acceptance.
- **Next application task:** `swarm-traefik-deploy-and-verify`. The shared Swarm/Traefik
  contract is locked and the HA code + stack + mini-CA runbook are added; see
  [SITE_C_SwarmTraefikContract.md](../SITE_C_SwarmTraefikContract.md) and
  [docs/runbooks/07-swarm-traefik-commands.md](runbooks/07-swarm-traefik-commands.md)
  (per-site version:
  [docs/runbooks/07-swarm-traefik-per-site-commands.md](runbooks/07-swarm-traefik-per-site-commands.md)).
  Hostname `todo.cluster.lan` (single URL), mini CA, per-worker `backend:<commit>` image,
  `DB_HOSTS` failover, one replica per site, Swarm secrets, gateway NAT 443→Traefik.
  Start with the read-only manager-c Swarm preflight. Uploads remain deferred. Three
  temporary worker backends are not one HA application.

## All-site temporary backend milestone (user-reported)

- User reports Site C backend success with all backend functionalities working, and
  Sites A/B also reported success. See
  [SITE_C_BackendAllSitesReported.md](../SITE_C_BackendAllSitesReported.md).
- This is a reported milestone, not sandbox-verified lab evidence. Capture worker health,
  smoke PASS, browser CRUD, and cross-manager Galera visibility before final HA acceptance.
- **Next application task:** `swarm-traefik-shared-app`, starting with read-only Swarm
  preflight on manager-c. Do not skip the hostname/TLS/image/DB-failover/secrets contract.

## Shared Swarm/Traefik deployed live (2026-12-05, user-executed)

- The shared stack is deployed: `todo_app` **3/3** (`backend:6242ad2`, one replica per
  worker) and `todo_traefik` **3/3** (`traefik:v3.8.0`, global on workers).
- **Traefik FILE-provider fix:** workers cannot use the Traefik Swarm provider
  ("This node is not a swarm manager"), which gave HTTPS 404. The router/service now live
  in `infra/backend/traefik-dynamic.yaml` (FILE provider); the stack no longer mounts the
  Docker socket or passes `--providers.swarm*`. The config was republished as
  **`traefik_dynamic_v2`** (Swarm configs are immutable). These fixes are now committed.
- **Site B node names:** Site B joined Swarm as `manager` and `worker` (not
  `manager-b`/`worker-b`); its Garage hostname is `infra` (tag `infra-b`). Runbooks updated.
- **Ingress + client:** gw-c runtime DNAT (`ip todo_dnat` table) forwards 80/443 →
  172.16.3.12; the Ubuntu host trusts the lab CA and maps `todo.cluster.lan` →
  192.168.0.203. `curl https://todo.cluster.lan/healthz` → **ok**; the browser reaches the
  app. gw NAT is not yet persistent.
- **Remaining gap (HTTP 503):** the Galera `appuser` password ≠ the `db_password` Swarm
  secret (`APP_MY_APP`). Fix with `ALTER USER` per
  [00-absolute-guide.md](runbooks/00-absolute-guide.md) Part 7 (no redeploy needed).
- **Master operations guide:** [docs/runbooks/00-absolute-guide.md](runbooks/00-absolute-guide.md)
  — cold start, graceful shutdown, per-site Galera/Garage/backend/gateway/client commands,
  DB reconciliation, NAT persistence, and troubleshooting. Handoff:
  [SITE_C_AbsoluteStartStopGuide.md](../SITE_C_AbsoluteStartStopGuide.md).
