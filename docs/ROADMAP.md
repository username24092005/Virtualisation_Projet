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
| 4 | Galera: 3× MariaDB 11.4 (Docker, host network) on managers, `cluster-lan`, size 3 / Primary / Synced, test DB `notes_app` | ✅ done — loose end: `appuser` account (see below) |
| 5 | **Garage: 3-node S3 object storage on the infra VMs, zones a/b/c, replication factor 3** | Membership/layout verified in user output: 3 healthy nodes, zones a/b/c, layout v1; RF live config + S3 permissions/cross-site object test pending |
| 6 | Traefik + To-Do app as a Swarm stack on the workers (HTTPS, HTTP→HTTPS redirect, rolling update/rollback) | Partial preparation: Site A static HTML preview verified; backend/Swarm/Traefik not implemented |
| 7 | Observability: Prometheus + Grafana, alerts (MTTD), KPI dashboards (availability, p95, N+1 margin) | ⬜ |
| 8 | Backups: scheduled Galera dumps + restore procedure (scenario 5, RPO 5/15/30 min), Garage metadata snapshots | ⬜ |
| 9 | Security hardening for the audit: SSH keys only, rotate all `CHANGE_ME_*` passwords, non-root app containers, secrets out of Git/stack files, nmap surface check, Grafana admin password, Docker API unreachable | ⬜ |
| 10 | HA test campaign: scenarios 1–7 with RTO/RPO measurements, return-to-nominal checks; switch dev WAN → real Wi-Fi static routes; final report | ⬜ |

## Loose ends to close before / during increment 5

- [ ] **Galera `appuser`** (limited account for the app, audit S7) — commands in the runbook, step 0.
- [ ] Verify the `notes_app.notes` rows inserted correctly after the foreign-key fix (ids are not 1,2,3 under Galera).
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
- Current handoff: [SITE_A_WorkerPreviewVerified.md](../SITE_A_WorkerPreviewVerified.md).
- Next application task: `backend-contract-and-prerequisites`. Teammates can plan
  now; DB integration needs Galera/appuser verification, uploads need Garage tests.
- No evidence here changes the pending Garage status or completes increment 6.
- Commands-first version 2: [all-site HTML preview commands](../SITE_A_MultiSiteHtmlPreview.md)
  and `infra/frontend/deploy-preview.sh a|b|c`. Site A is already verified; B/C
  copies are optional and their deployment is pending. These independent previews
  are not a shared HA application and do not block backend planning.

## Latest Garage evidence and troubleshooting reference

- Supplied VM log timestamps: 2026-12-05. `garage status` shows three healthy v2.6.0
  nodes and zero queued resync items; layout v1 reports maximum zone redundancy.
- This supersedes earlier prepared-only Garage status, but not the pending S3
  acceptance test. Do not rerun initialization/layout apply to troubleshoot.
- Infra-c reports 1.9 GiB available disk vs 4.7 GiB assigned capacity; inspect disk
  headroom before filling storage. Assigned/usable layout capacity is not free space.
- [Project operations guide](../SITE_A_ProjectOperationsGuide.md): Docker concepts,
  component purpose/failure impact, safe verification commands, exact next S3 test.
