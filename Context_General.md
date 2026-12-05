# Context_General — 3-site high-availability virtualisation project

> Single entry point for any agent joining this project. Read this first, then the roadmap
> ([docs/ROADMAP.md](docs/ROADMAP.md)) and the active site handoff (`SITE_<X>_*.md`).
> **To start / run / shut down the whole project, use the master guide
> [docs/runbooks/00-absolute-guide.md](docs/runbooks/00-absolute-guide.md).**
> Last updated: 2026-12-05, from Site C's session. The shared Swarm/Traefik stack is
> deployed live (`todo_app` 3/3, `todo_traefik` 3/3); the Traefik FILE-provider fix is
> applied and committed; HTTPS + `/healthz` work from the Ubuntu host via gw-c NAT.
> Remaining gap: DB credential mismatch (HTTP 503), fixed via the absolute guide Part 7.
> Current Site C handoff: [SITE_C_AbsoluteStartStopGuide.md](SITE_C_AbsoluteStartStopGuide.md).

## 1. The project in one paragraph

Three students each build one **site** (A, B, C) of a distributed, fault-tolerant
infrastructure hosting a **To-Do List web app**. Each site = 4 Ubuntu Server VMs on a Windows
11 host (VirtualBox), 6.5 GB RAM budget per site. The app must survive the loss of a whole
site: Docker Swarm (3 managers, quorum 2/3), MariaDB Galera (3 nodes, RPO 0), Garage S3
storage (3 zones), BIND9 DNS (1 primary + 2 secondaries), Traefik reverse proxy. The course
evaluates 7 failure scenarios (RTO/RPO), 5 KPIs, and an 8-test security audit.

## 2. People, sites, addressing

- This update was written from **Site C's** session; the user explicitly owns Site C.
  Do not infer a new conversation's operator from historical labels: ask which site
  that teammate owns.
- Sites A and B belong to two colleagues who currently only keep their VMs powered on; the
  user (C) drives most of the build remotely over SSH via Tailscale.
- Domain actually in use: **`cluster.lan`** (older examples said `lab.test` / `gX.lan` —
  obsolete).

| | Site A | Site B | Site C (user) |
|---|---|---|---|
| LAN | 172.16.2.0/24 | 172.16.1.0/24 | 172.16.3.0/24 |
| gw | 172.16.2.1 | 172.16.1.1 | 172.16.3.1 |
| infra | 172.16.2.10 | 172.16.1.10 | 172.16.3.10 |
| manager | 172.16.2.11 | 172.16.1.11 | 172.16.3.11 |
| worker | 172.16.2.12 | 172.16.1.12 | 172.16.3.12 |

VM roles: **gw** (512 MB, router/NAT/nftables firewall, Tailscale subnet router in dev),
**infra** (1 GB, BIND9 + Garage), **manager** (2.5 GB, Swarm manager + Galera node),
**worker** (2.5 GB, Swarm worker, Traefik + app; worker-c may also run optional Ollama).
Site B's Linux hostnames are `manager`/`worker` but DNS names are `manager-b`/`worker-b`.

## 3. Network architecture (increment 1 — done)

- Each site: LAN adapter shared by the 4 VMs; only gw has a WAN side. All VMs use their gw
  (`.1`) as default gateway.
- **Dev WAN = Tailscale**, installed on the 3 gws only, as subnet routers:
  `tailscale up --advertise-routes=172.16.x.0/24 --accept-routes --snat-subnet-routes=false`.
  Routes approved in the admin console; key expiry disabled. The user's PC is on the tailnet
  with "use subnets", enabling SSH to every VM.
- **Final WAN = shared Wi-Fi + static routes** (course requirement, not yet validated).
  Known WAN addresses on the lab Wi-Fi (may change!): router 10.79.86.51, gw-a 10.79.86.202,
  gw-b 10.79.86.201, gw-c 10.79.86.203. Always re-verify with `ip -br a` / `ip route`.
- NAT must **not** masquerade inter-site traffic:
  `oifname "enp0s3" ip daddr != 172.16.0.0/16 masquerade` (nftables) — otherwise remote
  firewalls see WAN sources and drop DNS/Swarm/etc.
- Firewalls: nftables on gws, input/forward default DROP, established/ICMP/SSH allowed,
  inter-site ports: 53 tcp/udp (DNS), 2377/tcp + 7946 tcp/udp + 4789/udp (Swarm), 3306/tcp
  (SQL), 4444/4567/4568 tcp + 4567 udp (Galera), 3900–3903/tcp (Garage), 80/443 (app).
  **Loose end: gw-a rules not yet persistent across reboot.**
- Tailscale MTU is 1280 → Swarm overlay networks must use **MTU ≈ 1200**.
- Golden rule everywhere: cluster configs use **LAN IPs 172.16.x.x, never Tailscale 100.x**.

## 4. DNS (increment 2 — done)

- BIND9 on the 3 infra VMs. Zone `cluster.lan`: **primary infra-a** (172.16.2.10),
  **secondaries infra-b and infra-c** (`type secondary; primaries { 172.16.2.10; };`,
  zone file in `/var/cache/bind/`).
- Primary's `allow-transfer` / `also-notify` include 172.16.1.10 and 172.16.3.10; records for
  all 12 VMs + ns1/ns2/ns3; **bump the SOA serial on every edit**, then `rndc reload`.
- VMs resolve via their local infra first (Netplan nameservers: site infra, 172.16.2.10,
  1.1.1.1 fallback; search `cluster.lan`).
- Verified: `dig @172.16.3.10 worker-b.cluster.lan +short` → 172.16.1.12, etc.
- Gotcha: queries from a gw must force a LAN source (`dig -b 172.16.x.1 …`) because the
  firewalls only trust LAN sources.

## 5. Docker Swarm (increment 3 — done)

- One Swarm, 6 nodes: managers a/b/c (leader = manager-a) + workers a/b/c, all Ready.
  Joined with `--advertise-addr <LAN IP>`; tokens from manager-a
  (`docker swarm join-token manager|worker`). **Never create a second Swarm.**
- Overlay network tested with a 2-replica nginx service (since removed).
- Docker Engine 29.x on managers/workers. Infra VMs are **not** Swarm members.
- Swarm services (app, Traefik) come in increment 6; Galera and Garage deliberately run as
  **plain Docker containers with host networking** (fixed LAN addresses, quorum software).

## 6. MariaDB Galera (increment 4 — done)

- 3× `mariadb:11.4` containers, one per manager, host networking, dir `~/todo-galera`
  (`compose.yaml`, `galera.cnf`, `root_pw`, `data/`).
- Cluster `cluster-lan`, `gcomm://172.16.2.11,172.16.1.11,172.16.3.11`, SST method
  `mariabackup`, user `sstuser`. Verified: `wsrep_cluster_size=3`, `Primary`, `Synced`,
  `wsrep_ready=ON`; cross-site write/read test passed; A's bootstrap flag removed
  (`bootstrap.yaml` deleted, container recreated without `--wsrep-new-cluster`).
- **Passwords are still the lab placeholders** `CHANGE_ME_ROOT` / `CHANGE_ME_SST` (and
  `CHANGE_ME_APP` for the app account). They replicate from A's data; rotate them together
  before the audit (S3/S5/S7), never commit them.
- Earlier test DB `notes_app`: tables `users(id, username)`, `notes(id, user_id FK, content)`,
  rows for alice/bob. **Galera auto-increment gotcha:** with 3 nodes each node uses a different
  offset/step (ids like 3, 6, … on C) — never assume ids 1,2,3; look up by name.
- Real application DB reported by user: **`app`**, with tables `audit_log`, `categories`,
  `files`, `note_tags`, `notes`, `tags`, `users`. The first backend maps tasks to `app.notes`.
  User verified the completion column exists as **`done TINYINT(1) NOT NULL DEFAULT 0`**
  (not the earlier proposed `is_done`). `category_id` is nullable; `content` is NOT NULL,
  so the backend always supplies a string. See
  [SITE_C_BackendTasksCrud.md](SITE_C_BackendTasksCrud.md).
- App account (audit S7): user verified `appuser'@'172.16.%` has
  SELECT/INSERT/UPDATE/DELETE on `app.*`. TCP login is user-reported working via
  all-site backend success; explicit evidence capture is still pending. Earlier
  `notes_app` grants are not sufficient.
- **Restart procedure after full shutdown** (also scenario 7): stop nodes one at a time
  (`docker compose stop -t 60`); last stopped has `safe_to_bootstrap: 1` in
  `data/grastate.dat`. On restart: boot VMs gw→infra→manager→worker; on the chosen node
  recreate `bootstrap.yaml` (`command: --wsrep-new-cluster`), start it, join the other two
  one by one, then remove the bootstrap flag. If all `safe_to_bootstrap: 0`, compare
  `seqno` (highest wins); if `seqno: -1` (crash), recover carefully — ask before guessing.
  **Never bootstrap two nodes** (split-brain). Single-node restarts need none of this.
- Replication ≠ backup: a DELETE replicates everywhere → scenario 5 needs scheduled dumps
  (increment 8).

## 7. Garage (increment 5 — user-reported functional on A/B/C)

- Goal: S3 object storage on the 3 infra VMs, zones a/b/c, `replication_factor = 3`,
  image `dxflrs/garage:v2.6.0`, host networking, dir `~/todo-garage`.
- User reports Garage functional on all sites. Collect acceptance evidence before
  upload integration: `garage status`, `garage layout show`, bucket/key permissions,
  and a cross-site S3 write/read test. See
  [SITE_C_SitePreviewAndGarageReported.md](SITE_C_SitePreviewAndGarageReported.md).
- Full runbook: [docs/runbooks/05-garage.md](docs/runbooks/05-garage.md); historical handoff:
  [SITE_C_GarageCluster.md](SITE_C_GarageCluster.md). Config templates in `infra/garage/`.
- Ports 3900 (S3) / 3901 (RPC) open inter-site; admin 3903 localhost-only. Shared
  `rpc_secret` (openssl rand -hex 32), never in Git. No bootstrap order; connect nodes with
  `garage node connect`, then `layout assign -z <zone> -c 5G` per node and
  `layout apply --version 1`. Bucket `todo-files`, key `todo-app-key` for the app.
- CLI: `sudo docker exec garage /garage …` (image is FROM scratch, no shell).
- Acceptance: 3 healthy nodes with roles; object written via one site readable via the
  other two.

## 8. What remains (increments 6–10)

6. **Traefik + To-Do app** as a Swarm stack on workers. Backend contract is agreed:
   Python Flask + Gunicorn, server-rendered Jinja2 HTML, PyMySQL, boto3 later, no CSS/JS,
   pre-created alice/bob selection, tasks mapped to `app.notes`. The temporary DB-only
   backend is reported successful on A/B/C. Shared Swarm/Traefik contract is locked:
   hostname `todo.cluster.lan` (single URL), mini CA + signed cert, per-worker
   `backend:<commit>` image, `DB_HOSTS` multi-manager failover, one replica per site via
   `node.labels.site`, Swarm secrets, gateway NAT 443→Traefik. Backend failover +
   secret-file code, `infra/backend/stack.yaml`, and runbook 07 are added. **Deployed live
   2026-12-05** (`todo_app` 3/3, `todo_traefik` 3/3); Traefik FILE-provider fix committed
   (config `traefik_dynamic_v2`, no Docker socket / Swarm provider on workers). Operate via
   [docs/runbooks/00-absolute-guide.md](docs/runbooks/00-absolute-guide.md); fix the DB
   credential mismatch (HTTP 503) with its Part 7. Uploads remain deferred. Optional Ollama on worker-c.
7. **Observability**: Prometheus + Grafana, alerting (MTTD ≤ 60 s), KPI dashboards; Grafana
   admin password changed (S5).
8. **Backups**: scheduled Galera dumps (RPO 5/15/30 min per group), restore drill for
   scenario 5; Garage metadata snapshots; backup-freshness alert (K5).
9. **Security hardening / audit**: S1 SSH keys only, no root/password login; S2 nmap from
   WAN shows only 80/443 + justified ports; S3 no secrets in Git/stack/`docker inspect`/
   image history; S4 app container non-root; S5 Grafana not admin/admin; S6 HTTPS redirect;
   S7 MariaDB unreachable from WAN + app account limited to its DB; S8 Docker API not
   reachable over the network. Rotate all `CHANGE_ME_*` passwords.
10. **HA test campaign + final WAN switch**: scenarios 1–7 with measured RTO/RPO and
    return-to-nominal proof; replace Tailscale with real Wi-Fi static routes (course
    requirement) and re-measure KPIs there; final report.

### Failure scenarios (course PDF)

| # | Event | RTO | RPO |
|---|---|---|---|
| 1 | App container killed | ≤ 15 s, automatic | 0 |
| 2 | Worker down 10 min, then back | no outage | 0 |
| 3 | Whole site down (gw cut), then back | ≤ 60 s | 0, no divergence |
| 4 | Swarm leader down, then back | ≤ 30 s | 0 |
| 5 | Human deletes all notes | ≤ 20 min restore | 5/15/30 min per group |
| 6 | App v1→v2 update, rollback if broken | ≤ 2 min | 0 |
| 7 | Two sites down, then back | ≤ 30 min, written procedure | 0 |

### KPIs

K1 availability ≥ 99%; K2 MTTD ≤ 60 s; K3 latency p95 ≤ 300 ms nominal (degraded target with
1 site down); K4 N+1 margin: remaining nodes CPU/RAM < 80% under load; K5 backup age always
< group RPO, alert if exceeded. Each needs measured value + proof (logs, Grafana, scans).

## 9. Repo, workflow, conventions

- Repo: `username24092005/Virtualisation_Projet`. Each Arena session must use its own
  current branch from its latest session note, not historical branch names in this
  document. This Site C update is on `arena/fa190166-virtualisation-projet`.
  PRs #1–#5 have been merged into main, including the Site A preview package.
- Layout: `docs/ROADMAP.md` (plan/status), `docs/runbooks/` (step-by-step guides),
  `infra/garage/` (config templates), `SITE_<X>_*.md` (per-task handoffs with YAML
  frontmatter: site, task_id, step, status, next_task, artifact_path, pushed),
  `Context_General.md` (this file).
- **Secrets never in Git** (audit S3): `.gitignore` excludes `garage.toml`, `root_pw`,
  `.env`, `secrets/`, `meta/`, `data/`, keys. Templates carry placeholders only.
- VM working dirs: `~/todo-galera` (managers), `~/todo-garage` (infra).
- The Arena sandbox **cannot reach the lab network** (172.16.0.0/16 / Tailscale): agents
  prepare commands/docs; the user executes on the VMs and pastes results back.
- Teaching style the user expects: beginner-friendly, exact copy-pasteable commands per VM,
  expected results, warnings before risky steps, verify each step before the next. The team
  convention (site A's context doc) asks for simple French; the user currently converses in
  English — follow the user's language.
- Hard rules from the team context: never recreate an independent Swarm; never bootstrap
  Galera on B/C while A runs; never `flush ruleset` on Swarm nodes blindly; re-verify WAN
  IPs/interfaces before network changes; preserve SSH access before applying DROP policies.

## 10. Current state snapshot (2026-12-04)

| Layer | State |
|---|---|
| VMs + LAN + routing/NAT/firewall (Tailscale dev WAN) | ✅ done (gw-a persistence loose end) |
| DNS `cluster.lan` primary + 2 secondaries | ✅ done |
| Swarm 3 managers + 3 workers, overlay | ✅ done |
| Galera 3 nodes + real DB `app` | ✅ done; `appuser` grants verified; backend TCP use user-reported successful |
| Garage | ✅ user-reported functional on A/B/C; acceptance evidence checklist pending |
| Traefik + app | 🟡 shared stack deployed live (`todo_app` 3/3, `todo_traefik` 3/3); FILE-provider fix committed; HTTPS + `/healthz` ok via gw-c NAT; DB credential mismatch (HTTP 503) pending — absolute guide Part 7 |
| Monitoring / backups / hardening / HA tests / real-WAN switch | ⬜ not started |

**Application next action:** the shared stack is deployed live. To operate the whole
project (start, run, shut down, recover) use
[docs/runbooks/00-absolute-guide.md](docs/runbooks/00-absolute-guide.md). The immediate
fix is the DB credential mismatch (HTTP 503): reconcile the Galera `appuser` password with
the `db_password` Swarm secret via the absolute guide Part 7 (no redeploy needed). Then
make gw NAT persistent (Part 8.2) and capture HA evidence. Deployment detail remains in
[SITE_C_SwarmTraefikContract.md](SITE_C_SwarmTraefikContract.md) and
[docs/runbooks/07-swarm-traefik-commands.md](docs/runbooks/07-swarm-traefik-commands.md).
Keep no CSS/JS unless the team explicitly changes the requirement. Defer uploads.
