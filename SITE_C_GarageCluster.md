---
site: C
task_id: garage-cluster
step: 5
status: completed
next_task: backend-contract-and-prerequisites
artifact_path: SITE_C_GarageCluster.md
pushed: true
---

# SITE C — Garage cluster (increment 5)

> Update 2026-12-04: user reports Garage functional on all sites. This handoff is now
> historical deployment guidance. Current milestone/next task:
> [SITE_C_SitePreviewAndGarageReported.md](SITE_C_SitePreviewAndGarageReported.md).

## Mental model & goal

Garage is the **"Fichiers" layer** of the 3-site HA project: one S3-compatible object store
spread across the three `infra` VMs, with **one zone per site (a/b/c)** and
**`replication_factor = 3`**, so every object exists in all three sites and survives the loss
of a whole site (failure scenarios 3 and 7). It is the storage backend the To-Do app will use
for file uploads in increment 6. Unlike Galera, Garage has **no bootstrap node and no start
order** — all nodes are equal.

**Status in one line:** user reports Garage functional on A/B/C. The original deployment
commands below remain useful as runbook guidance. Acceptance evidence should still be
collected via [SITE_C_SitePreviewAndGarageReported.md](SITE_C_SitePreviewAndGarageReported.md).

## Context & current state

What exists now (details in [Context_General.md](Context_General.md)):

- Increments 0–4 done: LAN/routing/NAT/firewalls (Tailscale dev WAN), DNS `cluster.lan`
  (primary infra-a, secondaries infra-b/c), Swarm (3 managers + 3 workers), Galera
  (3× `mariadb:11.4`, host network, `cluster-lan`, size 3 / Primary / Synced, test DB
  `notes_app`).
- This branch's PR #1 (merged): `docs/ROADMAP.md`, `docs/runbooks/05-garage.md`,
  `infra/garage/compose.yaml`, `infra/garage/garage.toml.template`, `.gitignore`.
- Galera loose end: `appuser` limited account created/verified? — **unconfirmed**, runbook
  step 0 closes it.

Key technical decisions for Garage:

| Decision | Value | Why |
|---|---|---|
| Image | `dxflrs/garage:v2.6.0` (pinned, same on all 3) | current stable; reproducible |
| Runtime | plain Docker + host networking, `~/todo-garage` | infra VMs are not Swarm members; fixed LAN addresses needed (same pattern as Galera) |
| Zones | `a`=infra-a, `b`=infra-b, `c`=infra-c | one failure domain per site |
| Replication | `replication_factor = 3` identical on all nodes | a copy in each site; mandatory identical |
| Addresses | LAN IPs only (`rpc_public_addr = <LAN IP>:3901`) | never Tailscale `100.x` |
| RAM | `block_ram_buffer_max = "64MiB"` | infra VMs have only 1 GB (default 256 MiB too big) |
| Admin API | `127.0.0.1:3903` | not reachable from WAN (audit S2) |
| Secrets | `rpc_secret` shared, chmod 600, never in Git | audit S3 |
| Ports | 3900/tcp S3, 3901/tcp RPC (3903 localhost) | already anticipated in gw nftables policy |

Node table:

| Node | VM | LAN IP | Zone |
|---|---|---|---|
| garage-a | infra-a | 172.16.2.10 | a |
| garage-b | infra-b | 172.16.1.10 | b |
| garage-c | infra-c | 172.16.3.10 | c |

## Commands & workflow

Full detail: [docs/runbooks/05-garage.md](docs/runbooks/05-garage.md). Execution order:

### 0. Close the Galera loose end (any manager)

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' -e "CREATE USER 'appuser'@'172.16.%' IDENTIFIED BY 'CHANGE_ME_APP'; GRANT SELECT, INSERT, UPDATE, DELETE ON notes_app.* TO 'appuser'@'172.16.%';"
sudo docker exec galera mariadb -uappuser -p'CHANGE_ME_APP' -e "SELECT COUNT(*) FROM notes_app.notes; SHOW DATABASES;"
# Expected: count works; SHOW DATABASES lists only notes_app + information_schema (audit S7)
```

### 1. Prepare each infra VM (A, B, C)

```bash
# Install Docker the same way as on the managers (official Docker repo):
# https://docs.docker.com/engine/install/ubuntu/
sudo docker --version && sudo docker compose version
mkdir -p ~/todo-garage && cd ~/todo-garage
sudo docker pull dxflrs/garage:v2.6.0
df -h /    # free disk; layout below declares 5G per node — adjust if needed
```

### 2. Shared RPC secret — generate ONCE (infra-a), share privately

```bash
openssl rand -hex 32
```

### 3. Config + compose on each infra VM (only NODE_IP and ZONE differ)

```bash
cd ~/todo-garage
NODE_IP=172.16.3.10        # infra-a: 172.16.2.10 | infra-b: 172.16.1.10 | infra-c: 172.16.3.10
ZONE=c                     # a | b | c
RPC_SECRET='PASTE_THE_SHARED_64_HEX_SECRET'

cat > garage.toml <<EOF
metadata_dir = "/var/lib/garage/meta"
data_dir = "/var/lib/garage/data"
db_engine = "lmdb"
metadata_auto_snapshot_interval = "6h"

replication_factor = 3
compression_level = 1
block_ram_buffer_max = "64MiB"

rpc_bind_addr = "0.0.0.0:3901"
rpc_public_addr = "$NODE_IP:3901"
rpc_secret = "$RPC_SECRET"

[s3_api]
s3_region = "garage"
api_bind_addr = "0.0.0.0:3900"

[admin]
api_bind_addr = "127.0.0.1:3903"
EOF
chmod 600 garage.toml

cat > compose.yaml <<'EOF'
services:
  garage:
    image: dxflrs/garage:v2.6.0
    container_name: garage
    network_mode: host
    restart: unless-stopped
    volumes:
      - ./garage.toml:/etc/garage.toml:ro
      - ./meta:/var/lib/garage/meta
      - ./data:/var/lib/garage/data
EOF

mkdir -p meta data
```

### 4. Firewalls

```bash
# On each infra VM (skip if ufw inactive):
sudo ufw allow from 172.16.0.0/16 to any port 3900 proto tcp
sudo ufw allow from 172.16.0.0/16 to any port 3901 proto tcp
# gws: 3900–3903/tcp inter-site already planned in nftables — verify it is applied.
# Road test from infra-c (refused = not started yet, OK; timeout = routing/firewall problem):
nc -zv 172.16.2.10 3901
nc -zv 172.16.1.10 3901
```

### 5. Start all 3 nodes (any order)

```bash
cd ~/todo-garage && sudo docker compose up -d
sudo docker logs garage --tail 20
```

### 6. Connect nodes (image is FROM scratch — no shell; always `/garage` via exec)

```bash
# On EACH node, get its ID (prints <64-hex>@172.16.x.10:3901):
sudo docker exec garage /garage node id
# On infra-b AND infra-c, connect to infra-a (discovery is transitive):
sudo docker exec garage /garage node connect <ID_OF_A>@172.16.2.10:3901
# Verify anywhere — expect 3 healthy nodes, NO ROLE ASSIGNED:
sudo docker exec garage /garage status
```

### 7. Layout (on any ONE node)

```bash
sudo docker exec garage /garage layout assign <ID_A> -z a -c 5G -t infra-a
sudo docker exec garage /garage layout assign <ID_B> -z b -c 5G -t infra-b
sudo docker exec garage /garage layout assign <ID_C> -z c -c 5G -t infra-c
sudo docker exec garage /garage layout show
sudo docker exec garage /garage layout apply --version 1
```

### 8. Bucket + app key (on any ONE node)

```bash
sudo docker exec garage /garage bucket create todo-files
sudo docker exec garage /garage key create todo-app-key
sudo docker exec garage /garage bucket allow --read --write --owner todo-files --key todo-app-key
sudo docker exec garage /garage key info todo-app-key --show-secret
# Record Key ID (GK…) + Secret key privately for increment 6 (Swarm secrets, not stack file)
```

### 9. Cross-site verification

```bash
sudo apt install -y awscli
export AWS_ACCESS_KEY_ID='GK...'
export AWS_SECRET_ACCESS_KEY='...'
echo "hello from site C" > /tmp/test.txt
aws --endpoint-url http://172.16.3.10:3900 --region garage s3 cp /tmp/test.txt s3://todo-files/test.txt
aws --endpoint-url http://172.16.2.10:3900 --region garage s3 cp s3://todo-files/test.txt /tmp/from-a.txt
aws --endpoint-url http://172.16.1.10:3900 --region garage s3 cp s3://todo-files/test.txt /tmp/from-b.txt
cat /tmp/from-a.txt /tmp/from-b.txt   # both must print "hello from site C"
```

### Git workflow executed for this handoff

```bash
git add SITE_C_GarageCluster.md Context_General.md README.md
git commit -m "Add site C Garage handoff and general project context"
git push origin arena/fa190166-virtualisation-projet
# Verification:
git log --oneline -2
gh pr view 1 --json state   # PR #1 (roadmap+runbook) already MERGED
```

## Code & artifacts

| Path | Purpose |
|---|---|
| `docs/runbooks/05-garage.md` | full runbook (source of truth for deployment) |
| `docs/runbooks/05-garage-commands.md` | commands-only edition, one block per site |
| `infra/garage/compose.yaml` | compose file, identical on all 3 infra VMs |
| `infra/garage/garage.toml.template` | config template with placeholders (no secrets) |
| `docs/ROADMAP.md` | 10-increment plan and statuses |
| `Context_General.md` | whole-project context for any agent |
| `.gitignore` | excludes `garage.toml`, secrets, `meta/`, `data/` (audit S3) |

Contracts the next agent needs:

- S3 endpoint for the app: `http://172.16.{2,1,3}.10:3900`, region `garage`, bucket
  `todo-files`, key `todo-app-key` (credentials delivered via Swarm secrets in increment 6).
- Galera endpoint for the app: managers' LAN IPs `172.16.{2,1,3}.11:3306`, DB `notes_app`,
  user `appuser` (limited to `notes_app`, audit S7).
- Garage CLI pattern: `sudo docker exec garage /garage <cmd>` (no shell in the image).

## What is next

**Immediate task `garage-deploy-verify`** (user executes on the VMs, agent guides):

1. Runbook step 0 (`appuser`) → steps 1–9 above, in order.
2. Acceptance criteria:
   - [ ] `garage status`: 3 healthy nodes, zones a/b/c, roles assigned
   - [ ] `garage layout show`: version 1 applied, replication factor 3
   - [ ] object written via site C reads back via A's and B's endpoints
   - [ ] `appuser` sees only `notes_app` (S7)
   - [ ] no secret committed to Git (S3)
3. Optional resilience preview: stop garage on infra-c, read/write via A still works, restart
   C, it resyncs automatically.

**Then increment 6 (`traefik-app-stack`):** Traefik + To-Do app as a Swarm stack on the
workers; app → Galera (`appuser`), app → Garage (S3 key above); HTTPS + HTTP→HTTPS redirect
(audit S6); rolling update/rollback (scenario 6). Start by choosing/building the app image
and writing `stack.yaml` with Swarm secrets.
