---
site: A
task_id: project-operations-guide
step: 4
status: completed
next_task: garage-s3-cross-site-verification
artifact_path: SITE_A_ProjectOperationsGuide.md
pushed: true
---

# Project understanding and troubleshooting reference — Sites A, B, C

## Mental model & goal

Understand what each layer does, then diagnose failures from the outside inward
without rebuilding or damaging the cluster. This reference explains the architecture,
important commands, expected results, and what each check does **not** prove.
Documentation is completed; outstanding live acceptance tests remain outstanding.

## Context & current state

Based on repository configs, earlier user VM outputs, and the latest Garage outputs.
The agent cannot directly access the lab. Do not confuse historical verification with
continuous monitoring. The pasted Garage logs carry timestamp 2026-12-05 UTC; that is
the VM-reported time, not an independently verified clock. Check clocks if inconsistent.

| Component | Evidence / current limit |
|---|---|
| Routing, DNS, firewall, Swarm | Previously configured per project context; recheck live when troubleshooting |
| MariaDB + Galera | Previously verified 3 nodes, Primary/Synced; appuser verification still not evidenced |
| Garage | Latest user output: 3 healthy nodes, zones a/b/c, layout v1, maximum zone redundancy, resync queues 0 |
| Garage S3 use | Bucket/key permissions and cross-site upload/download still need proof |
| HTML website | Site A container and HTTP 200 verified; Windows browser works via SSH local forward |
| B/C website previews | Command package available; no deployment evidence provided here |
| Backend / final ingress | Not implemented in this branch: no task persistence, uploads, Traefik/HTTPS app stack, or proven app failover |

### Address map

| Role | Site A | Site B | Site C |
|---|---|---|---|
| gateway | 172.16.2.1 | 172.16.1.1 | 172.16.3.1 |
| infra: DNS + Garage | 172.16.2.10 | 172.16.1.10 | 172.16.3.10 |
| manager: Swarm + Galera | 172.16.2.11 | 172.16.1.11 | 172.16.3.11 |
| worker: application | 172.16.2.12 | 172.16.1.12 | 172.16.3.12 |

Domain: `cluster.lan`. Cluster peers use LAN IPs, never Tailscale addresses.
Gateway WAN/Tailscale addresses may change: inspect them instead of guessing.

## 1. Image, container, VM, and stored data

### What is inside what?

```text
Windows PC
└── VirtualBox
    └── Ubuntu VM (infra / manager / worker)
        ├── Linux kernel + Docker Engine
        ├── locally stored Docker images (read-only application templates)
        ├── containers created from images (isolated application processes)
        └── persistent host directories / Docker volumes mounted into containers
```

An **image** is a packaged filesystem and startup metadata: executable, libraries,
configuration defaults and sometimes minimal user-space OS files. It is not running
and does not include a running Linux kernel. A **container** is a created instance
of an image, with its configuration, isolated processes and normally a writable layer;
it can be running or stopped. Containers on an Ubuntu VM share that VM's kernel.
They are not additional full VirtualBox VMs.

Think **image = recipe; container = prepared instance of that recipe**. One image
can create multiple independent containers. Downloading an image does not start it.

| Software | Image | Container | Where important content lives |
|---|---|---|---|
| MariaDB with Galera | `mariadb:11.4` | `galera` on each manager | `~/todo-galera/data/` mounted as DB storage, per project context |
| Garage | `dxflrs/garage:v2.6.0` | `garage` on each infra VM | `~/todo-garage/meta/`, `data/`; secret config mounted from `garage.toml` |
| HTML preview | `nginxinc/nginx-unprivileged:stable-alpine` | `todo-html-a` (optional b/c) on workers | HTML bind-mounted read-only from a host directory |

We **run MariaDB, Garage and Nginx in containers created from images**. We did not
create our own HTML image: Nginx's existing image supplies the server, and our HTML
file is mounted into its container. Galera is the replication technology used by
MariaDB, not a fourth independent container alongside each `galera` container.

A bind mount makes a host path visible inside a container. Example from Garage:

```yaml
volumes:
  - ./garage.toml:/etc/garage.toml:ro
  - ./meta:/var/lib/garage/meta
  - ./data:/var/lib/garage/data
```

Here `./data` on the VM appears as `/var/lib/garage/data` inside Garage. `:ro` means
read-only. The image does not contain the current user data. Removing/recreating
a container loses its writable layer, but correctly mounted host data stays on the
VM; deleting that host directory or losing its disk still loses data. Stopping a
container does not delete it or its data. `docker exec` runs another process inside
an already-running container; it does not SSH into a new VM.

### Why Docker helps (and its limits)

- Consistent versions and dependencies across sites; fewer manual package differences.
- Clear start/stop/log/inspection commands and versioned deployment configuration.
- Isolation of processes/filesystems and resource/security settings.
- Easier controlled replacement, updates and rollback, if image/config/data are managed.
- Lower overhead than another full VM per application.

Without Docker these programs could still be installed directly on Ubuntu, but
installation, dependency isolation and reproducibility would require other tooling.
**Docker itself does not replicate data, provide backups, or make an app highly
available.** Galera/Garage handle their replication; Swarm can schedule only services
actually deployed through Swarm. A compromised privileged container or Docker access
can affect the host; containers are not equivalent to VM security boundaries.
A version tag can move; an image digest identifies exact image content.

## Commands & workflow

### Safety rules and tool prerequisites

Most commands below are read-only. Sections marked **controlled write test** create
small diagnostic data; do not execute them without the stated prerequisites.
`sudo docker` is needed unless the VM has deliberately configured other Docker access.
Do not publish secret configs, full inspect output, passwords or access keys.

Never use these as troubleshooting shortcuts: Docker/Swarm reinitialization,
`docker system prune`, deleting data directories, `compose down -v`, `nft flush ruleset`,
bootstrapping two Galera nodes, or rebooting all sites. No restart is needed just to
inspect a healthy service. Capture errors before considering recovery.

Tools used: `curl`, `dig` (`dnsutils`), `nc` (`netcat-openbsd`), `mariadb`
(`mariadb-client`), and AWS CLI for the optional S3 test. On Ubuntu install **only
missing client tools** on the VM where needed; do not install another database server.
Package installation needs working package-network access and administrative approval.

```bash
# Optional client tools, only if missing and needed for your checks:
sudo apt-get update
sudo apt-get install -y curl dnsutils netcat-openbsd mariadb-client
```

### 2. Network, gateway, routes, and Tailscale

**Purpose:** connect VMs within/between sites and provide an authorized path from
Windows. Without routing, healthy services can be unreachable. Docker cannot fix
missing routes or failed gateways. Tailscale is the development transport on gateways;
final shared-Wi-Fi routing remains a separate project acceptance item.

On the affected Ubuntu VM (any role):

```bash
hostname
ip -4 -br address
ip route
timedatectl status
df -h
free -h
```

Expected: the correct LAN IP from the table, default route through its site gateway,
sufficient disk/RAM, reasonable synchronized time. Disk exhaustion can break otherwise
correct DB/object services; clock errors can break signed S3 requests and TLS.

On **each gateway**, inspect forwarding and the chosen WAN path:

```bash
sysctl net.ipv4.ip_forward
ip -4 -br address
ip route
sudo tailscale status
sudo tailscale ip -4
```

Expected `net.ipv4.ip_forward = 1` for routing. Tailscale status is useful only when
that transport is in use; it does not prove subnet routes/ACLs are correct. Do not
post account listings publicly. Check service ports too; ping failure alone does
not prove a host is down because ICMP may be filtered.

### 3. Firewall — nftables on gateways

**Purpose:** permit intended flows and restrict unwanted access. Without a firewall,
DB/cluster/admin services may be exposed; with wrong rules, legitimate flows fail.
NAT must not hide inter-site LAN sources behind WAN addresses where LAN-only rules
are expected. A firewall does not create a listening server or a missing route.

On the **relevant gateway**:

```bash
sudo systemctl is-active nftables
sudo systemctl is-enabled nftables
sudo nft list ruleset
sudo nft -c -f /etc/nftables.conf
```

Interpretation: `active`/`enabled` concerns the service; the live `nft list ruleset`
is what is enforced. `nft -c` only checks whether the stored configuration can be
loaded; it does **not** apply it and does not prove it matches live rules. Review
persistence carefully: gw-a persistence was previously noted as unfinished. Keep
console access before any future firewall change. Do not blindly save all Docker
or Tailscale-generated dynamic rules as a permanent firewall configuration.

| Flow | Ports | Intended scope |
|---|---|---|
| SSH | TCP 22 | Authorized administration only |
| DNS | TCP/UDP 53 | Lab clients, authoritative transfers between infra nodes |
| Swarm control | TCP 2377 | Workers/managers to managers as required |
| Swarm discovery/data | TCP/UDP 7946, UDP 4789 | Swarm nodes only |
| MariaDB | TCP 3306 | Authorized app/admin sources, never public WAN |
| Galera | TCP/UDP 4567, TCP 4568, TCP 4444 | Manager DB peers only |
| Garage S3 | TCP 3900 | Authorized lab app/test clients |
| Garage RPC | TCP 3901 | Infra peers |
| Garage admin | TCP 3903 | Localhost only; do not open WAN/inter-site |
| Final web ingress | TCP 80/443 | Planned Traefik access |
| Temporary HTML preview | TCP 8080 | Worker LAN; use SSH tunnel from Windows |

From a **worker** to backend endpoints (example A endpoints):

```bash
nc -zv -w 3 172.16.2.11 3306
nc -zv -w 3 172.16.2.10 3900
```

From **infra-a** to Garage peers:

```bash
nc -zv -w 3 172.16.1.10 3901
nc -zv -w 3 172.16.3.10 3901
```

Succeeded means a TCP connection was accepted, not that authentication/replication
works. Refused usually means a reachable host with no listener (or explicit reject).
Timeout can mean routing, filtering, return-path trouble or a down host: it is not
proof of which one. Galera SST/IST ports may listen only when needed, so a failed
idle check on 4444/4568 alone is not a cluster-health verdict. TCP `nc` does not test UDP.
Docker publication can bypass UFW; examine actual firewall rules and exposure.

### 4. DNS — BIND9 on infra-a/b/c

**Purpose:** map names such as `worker-b.cluster.lan` to LAN IPs, and replicate the
zone to secondaries. Without lab DNS, names fail but correctly routed IP access can
still work. Public DNS servers do not know this private `cluster.lan` zone.

On **each infra VM**:

```bash
sudo systemctl is-active bind9
sudo named-checkconf
sudo rndc status
sudo journalctl -u named -u bind9 -n 40 --no-pager
```

Ubuntu may log under `named` while `bind9` is a service alias. Expected active,
no syntax errors, and no repeated load/transfer failures. Before any future DNS edit,
find the actual zone filename in `/etc/bind/named.conf.local`; do not assume its path.
After an authorized primary-zone edit, increment SOA serial, validate that actual
zone file with `named-checkzone cluster.lan /actual/zone/file`, then `rndc reload`.
That reload is a change operation, not part of routine diagnosis.

From a **worker/manager** with lab access, query each server directly:

```bash
for dns in 172.16.2.10 172.16.1.10 172.16.3.10; do
  echo "=== DNS $dns ==="
  dig +time=2 +tries=1 @"$dns" worker-a.cluster.lan A +short
  dig +time=2 +tries=1 @"$dns" worker-b.cluster.lan A +short
  dig +time=2 +tries=1 @"$dns" worker-c.cluster.lan A +short
  dig +time=2 +tries=1 @"$dns" cluster.lan SOA +short
  dig +tcp +time=2 +tries=1 @"$dns" worker-a.cluster.lan A +short
done
getent ahostsv4 worker-a.cluster.lan
resolvectl status
```

Expected A records: A `.2.12`, B `.1.12`, C `.3.12`, and equal SOA serials after
transfers converge. Direct `dig @server` succeeds but `getent` fails: check the
client's resolver configuration. A query from **gw-a** may require a LAN source:

```bash
dig -b 172.16.2.1 +time=2 +tries=1 @172.16.2.10 worker-b.cluster.lan +short
```

Use source `172.16.1.1` on gw-b or `172.16.3.1` on gw-c, not the A source everywhere.

### 5. Docker Engine, Compose, and Swarm

**Purpose:** Docker runs applications; Compose describes local container settings;
Swarm coordinates services across multiple nodes. Without Docker, this container
setup cannot run. Without Swarm, the current plain containers can still run, but
future Swarm service placement/recovery is unavailable.

On **managers/workers/infra** that run containers:

```bash
sudo systemctl is-active docker
sudo docker version
sudo docker compose version
sudo docker image ls
sudo docker ps -a
sudo docker stats --no-stream
sudo docker info --format 'swarm={{.Swarm.LocalNodeState}} manager={{.Swarm.ControlAvailable}}'
```

`ps -a` includes stopped containers; an image appearing in `image ls` does not mean
it is running. `Up` does not prove the application is responding. Infra nodes are
intentionally **not** Swarm members; managers/workers should be active in the
existing cluster. Do not initialize a Swarm on an infra node.

On **any Swarm manager**:

```bash
sudo docker node ls
sudo docker service ls
sudo docker stack ls
sudo docker network ls
```

Expected six existing nodes: 3 managers + 3 workers Ready, one manager Leader and
two Reachable in a healthy three-manager cluster. An empty service/stack list is
possible at this stage: plain `galera`, `garage` and `todo-html-a` containers do not
appear there. Swarm does not automatically manage them. Later, inspect a deployed
service with `docker service ps SERVICE_NAME --no-trunc` using its real name.

### 6. MariaDB + Galera — managers

**MariaDB purpose:** store structured application records (users/notes, later real
tasks). Without it, our future backend cannot persist/query SQL records unless
another storage design replaces it. The current static HTML page does not use it.

**Galera purpose:** replicate committed DB changes among manager DB nodes and
use cluster membership/quorum to avoid independent writable copies during a
partition. Without Galera, a single DB is a single failure point unless some other
replication/failover design replaces it. Replication does not route app connections:
the backend still needs tested endpoint retry/failover. With three voting nodes,
loss of one normally leaves quorum; loss of two normally stops safe writes.

On **each manager**:

```bash
cd "$HOME/todo-galera"
sudo docker compose ps
sudo docker logs --tail 60 galera
sudo ss -ltnp 'sport = :3306'
sudo docker inspect galera --format '{{range .Mounts}}{{println .Source "->" .Destination}}{{end}}'
sudo docker exec -it galera mariadb -uroot -p
```

The last command opens an interactive SQL client and prompts for the existing root
password. Do not put it on the command line. Inside that client run:

```sql
SHOW GLOBAL STATUS WHERE Variable_name IN (
  'wsrep_cluster_size', 'wsrep_cluster_status', 'wsrep_connected',
  'wsrep_ready', 'wsrep_local_state_comment', 'wsrep_cluster_state_uuid'
);
SHOW DATABASES;
SHOW TABLES FROM notes_app;
SHOW CREATE TABLE notes_app.users;
SHOW CREATE TABLE notes_app.notes;
SELECT COUNT(*) AS note_count FROM notes_app.notes;
EXIT;
```

Healthy nominal result on all three: `wsrep_cluster_size=3`,
`wsrep_cluster_status=Primary`, `wsrep_connected=ON`, `wsrep_ready=ON`,
`wsrep_local_state_comment=Synced`; cluster state UUID should agree. Counts/schema
checks verify reads, not complete content equality or a fresh replication write.
Never assume ids are consecutive: Galera uses per-node auto-increment offsets.

To check **actual remote application access**, from a **worker** with `mariadb-client`:

```bash
mariadb --connect-timeout=5 -h 172.16.2.11 -u appuser -p -D notes_app \
  -e 'SELECT CURRENT_USER(); SHOW GRANTS; SHOW TABLES; SELECT COUNT(*) FROM notes;'
```

Repeat with hosts `172.16.1.11` and `172.16.3.11`. Use the actual privately supplied
app password. Expect only intended privileges (SELECT/INSERT/UPDATE/DELETE on
`notes_app.*`; a `USAGE` grant is normal), not global administrative privileges.
A localhost test inside the DB container does not prove the remote source matches
`appuser`'s allowed host rule. Access denied: investigate account/host/password and
grants, not only ports. Unknown table/database: inspect actual schema first.

**Recovery warning:** after a total Galera shutdown, recovering a primary component
requires a deliberate safe-bootstrap procedure. Do not run `--wsrep-new-cluster`
while another primary component runs; do not bootstrap two nodes. See the existing
Galera context and ask the DB owner before recovery. Replication is not backup:
accidental deletes replicate too. Backups and restore drills remain separate work.

### 7. Garage — object storage on infra-a/b/c

**Purpose:** store binary files/attachments through an S3-compatible API, separately
from SQL records. Without Garage, SQL tasks and the static page can still work,
but planned uploads/shared attachments lack the chosen replicated object store.
SQL could later store object keys/metadata; Garage stores object content. The
current HTML page has no upload/backend connection to Garage.

On **each infra VM**:

```bash
cd "$HOME/todo-garage"
sudo docker compose ps
sudo docker logs --tail 50 garage
sudo docker exec garage /garage status
sudo docker exec garage /garage layout show
sudo docker exec garage /garage bucket list
sudo ss -ltnp | grep -E ':(3900|3901|3903)\b'
df -h "$HOME/todo-garage/data" "$HOME/todo-garage/meta"
# Print only replication factor, never the secret-bearing full config:
grep -E '^[[:space:]]*replication_factor[[:space:]]*=' "$HOME/todo-garage/garage.toml"
```

Expect 3900 S3 and 3901 RPC on intended interfaces, 3903 admin only on loopback,
replication factor 3 in each config, and enough disk space. `grep` finding no listener
line needs investigation; use `ss` without the filter to inspect. Garage's image has
no ordinary shell: use `/garage` directly, not `docker exec garage bash`.

#### Your latest Garage output explained

| Field | Meaning in your output |
|---|---|
| Healthy nodes | Three nodes reachable/healthy from this node's view at that moment |
| ID | Persistent node identity, not an IP or password |
| Hostname | OS-reported name; B showing `infra` is not a fault by itself |
| Address `:3901` | Internal node-to-node RPC address, **not** browser/S3 endpoint |
| Tags `[infra-a/b/c]` | Human-readable labels |
| Zone `a/b/c` | Distinct placement/failure domains assigned to the three sites |
| Capacity `4.7 GiB` | Configured storage contribution; 5 decimal GB is about 4.66 GiB |
| DataAvail | Reported free backing-disk availability, not number of replicated objects or cluster logical capacity |
| ResyncQueue `0` | No queued resynchronization items reported at that instant; not an end-to-end integrity test |
| Version `v2.6.0` | All three nodes report the same Garage version |
| Layout version `1` | A layout has been applied; this is not the Garage software version |
| Zone redundancy `maximum` | Current layout maximizes zone separation under its replication configuration |
| Usable capacity `100%` | The listed assigned node capacity can be used by the layout; **not** 100% free disk |

Your result is good evidence that the **Garage cluster is formed and has a valid
three-zone layout**. The handshake lines describe a successful CLI/RPC connection,
not an error. With configured replication factor 3, the design places object data
across sites; the output alone does not prove a successful client upload/read,
correct bucket permissions, data persistence, or a measured outage recovery time.

Three nodes each assigned about 4.7 GiB do **not** provide 14.1 GiB of distinct user
files when every block has three copies: rough logical capacity is about one node's
assigned capacity before overhead/imbalance/free-space limits. Your infra-c reports
only 1.9 GiB free on its backing storage, less than its 4.7 GiB assignment; that can
limit actual safe writes. Inspect disks before increasing stored data; do not delete
Garage data to free space. Real capacity also depends on other users of that filesystem.

Inspect the expected bucket and key metadata (no secret-output option):

```bash
sudo docker exec garage /garage bucket info todo-files
sudo docker exec garage /garage key info todo-app-key
```

If missing, bucket/key setup still needs the owner to complete the existing Garage
runbook. Do not regenerate keys or change an applied layout just to fix a read test.
Do not assume key ownership means the desired least-privilege app policy is settled.

#### Controlled write test — prove S3 across endpoints

Run from **one authorized Ubuntu VM** with AWS CLI installed and access to all three
3900 endpoints. Use the existing bucket `todo-files` and a privately supplied key
with read/write access. `command -v aws` must succeed; installation of AWS CLI is a
separate prerequisite using your approved package method. No credentials in Git.
These commands are for **Bash**, not PowerShell.

```bash
command -v aws
read -r -s -p 'Garage access key ID: ' AWS_ACCESS_KEY_ID; printf '\n'
read -r -s -p 'Garage secret access key: ' AWS_SECRET_ACCESS_KEY; printf '\n'
export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
# Prevent a pre-existing temporary AWS session token from interfering:
unset AWS_SESSION_TOKEN
export AWS_DEFAULT_REGION=garage AWS_EC2_METADATA_DISABLED=true

# Keep files/key names unique. This creates one small diagnostic object.
(
  set -e
  TEST_DIR=$(mktemp -d)
  TEST_KEY="diagnostics/garage-$(date -u +%Y%m%dT%H%M%SZ)-${TEST_DIR##*/}.txt"
  printf 'Garage cross-site diagnostic\n' > "$TEST_DIR/source.txt"
  aws --endpoint-url http://172.16.2.10:3900 --region garage \
    s3 cp "$TEST_DIR/source.txt" "s3://todo-files/$TEST_KEY"
  aws --endpoint-url http://172.16.1.10:3900 --region garage \
    s3 cp "s3://todo-files/$TEST_KEY" "$TEST_DIR/from-b.txt"
  aws --endpoint-url http://172.16.3.10:3900 --region garage \
    s3 cp "s3://todo-files/$TEST_KEY" "$TEST_DIR/from-c.txt"
  cmp "$TEST_DIR/source.txt" "$TEST_DIR/from-b.txt"
  cmp "$TEST_DIR/source.txt" "$TEST_DIR/from-c.txt"
  printf 'PASS: uploaded via A, identical reads via B and C.\n'
  printf 'Diagnostic object: s3://todo-files/%s\nLocal files: %s\n' "$TEST_KEY" "$TEST_DIR"
  # Optional controlled cleanup of ONLY this newly created object:
  # aws --endpoint-url http://172.16.2.10:3900 --region garage s3 rm "s3://todo-files/$TEST_KEY"
)
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION AWS_EC2_METADATA_DISABLED
```

Record PASS or the exact error, but no keys. The test leaves one tiny diagnostic
object unless its explicit cleanup line is enabled. Successful reads via B/C prove
S3 endpoint access/content equality, not by themselves where physical blocks were
served from; the distributed system can retrieve data from peers. Combine this with
layout/replication configuration and planned failure tests for resilience proof.
No outage test is required here. Never stop multiple nodes casually.

### 8. Website, Nginx, browser, and SSH tunnel

**Purpose:** Nginx serves HTML to the browser. Without a web server there is no HTTP
page even if all databases are healthy. Without backend logic, HTML alone cannot
create/save real tasks. Without a reachable ingress path, a healthy server may be
invisible from Windows.

On **worker-a**:

```bash
sudo docker ps -a --filter name=todo-html-a
sudo docker logs --tail 40 todo-html-a
sudo docker exec todo-html-a nginx -t
sudo docker port todo-html-a
sudo docker inspect todo-html-a \
  --format 'user={{.Config.User}} readonly={{.HostConfig.ReadonlyRootfs}}'
curl --fail --show-error --connect-timeout 5 -I http://172.16.2.12:8080/
curl --fail --show-error http://172.16.2.12:8080/ | grep -F '<h1>To-Do List</h1>'
```

Expected Up, config successful, publication `172.16.2.12:8080`, user 101:101,
read-only true, HTTP 200 and the correct heading. For B/C (if deployed), use
`todo-html-b` with `172.16.1.12`, or `todo-html-c` with `172.16.3.12`.

On **gw-a** confirm its path to the worker:

```bash
whoami
ip -4 -br address
sudo tailscale ip -4
curl --fail --show-error --connect-timeout 5 -I http://172.16.2.12:8080/
```

On **Windows PowerShell**, reopen the tunnel only if one is not already running:

```powershell
$Gateway = Read-Host 'Reachable gw-a WAN or Tailscale IP'
Test-NetConnection $Gateway -Port 22
# Continue only if TcpTestSucceeded is True:
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18080:172.16.2.12:8080 "vboxuser@$Gateway"
```

Keep that terminal open. In a **second Windows PowerShell window**:

```powershell
curl.exe --fail --show-error --max-time 10 -I http://127.0.0.1:18080/
```

Browser URL: `http://127.0.0.1:18080/`. This localhost is Windows, not the VM.
Windows direct SSH to 172.16.2.12 previously timed out; the tunnel uses a reachable
gateway instead. It does not repair or prove the direct route. A wrong username
causes authentication trouble, not the observed pre-authentication TCP timeout.
Friends need their own authorized gateway access/tunnels. See
`SITE_A_MultiSiteHtmlPreview.md` for all B/C commands and distinct local ports.

### 9. Fast incident decision tree

| Symptom | First checks | Likely investigation, not an automatic diagnosis |
|---|---|---|
| Browser fails, worker curl is 200 | Gateway curl, Windows SSH port test, local tunnel URL/port | Browser-to-server network path; don't rebuild Nginx |
| Worker curl fails | Container ps/logs, Nginx test, publication, disk/RAM | Service startup/config/bind/mount or local network |
| IP works but hostname fails | Direct DNS queries vs getent, client resolver, SOA serials | DNS configuration/transfer/client settings |
| Port connects but SQL login fails | Remote appuser login and grants | Credentials, host matching, TLS/auth policy |
| MariaDB reachable but refuses safe writes | wsrep flags on all nodes | Quorum/sync problem; not a reason to bootstrap blindly |
| Garage nodes healthy but upload fails | S3 port 3900, bucket/key permissions, clock, disk, exact S3 error | RPC health is not S3 authentication/application success |
| Port test times out | Addresses/routes, gateway/firewall and return path | Could be filtering, routing or host down |
| HTML loads but Add task is disabled | Read preview limitations | Expected: backend not implemented, not a Galera fault |
| SQL/S3 are broken but static HTML still loads | Test dependencies independently | Expected: current page has no dependency on SQL/S3 |
| Swarm service list is empty | node ls, local docker ps | Plain containers are not Swarm services |

Check in order: **browser/tunnel → worker HTTP → container/host → network/DNS →
backend dependencies when actually used**. Do not change three components at once.
Save timestamps, VM name, command, output and expected result in the next handoff.
Sanitize logs before sharing; logs can contain application data or credentials.

## Code & artifacts

- `infra/garage/compose.yaml`: Garage host networking and persistent mounts.
- `infra/garage/garage.toml.template`: intended RF=3, ports, secret placeholder.
- `docs/runbooks/05-garage.md`: original deployment recipe; prefer password prompts
  and private secret handling over historical inline placeholder examples.
- `infra/frontend/deploy-preview.sh`: optional first HTML deployment per worker.
- `app/frontend/index.html`: static page only, no CSS/JS/backend.
- `SITE_A_WorkerPreviewVerified.md`: earlier browser/tunnel evidence.
- This guide records current findings; older pending-Garage statements in earlier
  handoffs describe their publication time, not the new membership/layout evidence.

### Repository workflow executed for this reference

The restored workspace initially contained files identical to the already-published
Site A branch while local history was behind. The agent fetched, byte-compared those
files against the remote, stashed the identical restored copies, and fast-forwarded
the **same branch** before editing. No branch switch, force-push, or data deletion.
The safety stash was retained.

```bash
git fetch origin
# After verifying restored file contents matched the published branch:
git stash push --include-untracked -m "Preserve restored files already identical to published Site A branch"
git merge --ff-only origin/arena/91696b4e-virtualisation-projet
# Prepared guide and updated README/context/roadmap, then checked:
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
git diff --check
git add SITE_A_ProjectOperationsGuide.md README.md Context_General.md docs/ROADMAP.md
git commit -m "Add project concepts and component troubleshooting reference"
git push origin arena/91696b4e-virtualisation-projet
git rev-parse HEAD
git ls-remote --heads origin arena/91696b4e-virtualisation-projet
git status --short
```

The seven offline tests check the existing HTML/deployment helper. They do not
validate the live SQL, DNS, firewall, S3, or Windows commands from the agent sandbox.

## What is next

**Next task: `garage-s3-cross-site-verification`.**

1. From an authorized client, confirm AWS CLI and existing bucket/key permission
   prerequisites, then run the unique-object controlled write/read test above.
2. Acceptance: upload succeeds through A, reads through B/C match byte-for-byte,
   replication factor is 3 on each node, queues settle, and free disk is adequate.
   Record results (never keys) in the responsible site's next handoff.
3. Inspect infra-c's reported low free space before capacity/load tests. Do not
   increase assigned capacity or delete data as a shortcut.
4. Verify remote least-privilege MariaDB access and agree backend/forms/schema
   before implementing actual task operations. Static HTML success does not test DB.
5. Plan failure drills, backups/restores and final Swarm/Traefik HTTPS separately.
   One healthy snapshot is not a guarantee of whole-site failover or a backup.

Teammates can begin planning now; do not reinstall working infrastructure. This
reference is shared from branch `arena/91696b4e-virtualisation-projet` until reviewed
and merged. In a separate Arena conversation, obey that session's own current branch.
