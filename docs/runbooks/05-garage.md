# Increment 5 — Garage: distributed S3 storage on the 3 infra VMs

> Commands-only edition (per site, copy-paste blocks): [05-garage-commands.md](05-garage-commands.md)

**Goal:** the "Fichiers" layer of the diagram. One S3-compatible object store spread over
infra-a / infra-b / infra-c, with **one zone per site** and **replication_factor = 3**, so every
file exists in all 3 sites and survives the loss of one whole site (scenarios 3 and 7).

| Node | VM | LAN IP | Zone |
|---|---|---|---|
| garage-a | infra-a | 172.16.2.10 | a |
| garage-b | infra-b | 172.16.1.10 | b |
| garage-c | infra-c | 172.16.3.10 | c |

Image: `dxflrs/garage:v2.6.0` (current stable, pinned — same tag on all 3 nodes).
Ports: **3900/tcp** S3 API, **3901/tcp** node-to-node RPC, **3903/tcp** admin (localhost only).
These are the "TCP 3900–3903" already anticipated in the gw firewall policy.

Like Galera, Garage runs as **plain Docker containers with host networking**, not a Swarm
service: the infra VMs are not Swarm members, and Garage needs fixed LAN addresses.

---

## Step 0 — Close the Galera loose end first (any manager, 2 min)

Create the limited app account (audit S7) if not already done:

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' -e "CREATE USER 'appuser'@'172.16.%' IDENTIFIED BY 'CHANGE_ME_APP'; GRANT SELECT, INSERT, UPDATE, DELETE ON notes_app.* TO 'appuser'@'172.16.%';"
sudo docker exec galera mariadb -uappuser -p'CHANGE_ME_APP' -e "SELECT COUNT(*) FROM notes_app.notes; SHOW DATABASES;"
```

Expected: the count works; `SHOW DATABASES` lists only `notes_app` + `information_schema`.

## Step 1 — Prepare each infra VM (A, B, C)

Docker is not yet installed on the infra VMs (only managers/workers have it). Install it the
same way as on the managers (official Docker repo, https://docs.docker.com/engine/install/ubuntu/),
so all nodes run the same Engine. Then:

```bash
sudo docker --version && sudo docker compose version   # both must print a version
mkdir -p ~/todo-garage && cd ~/todo-garage
sudo docker pull dxflrs/garage:v2.6.0
df -h /          # check free disk; we will declare 5G per node below
```

## Step 2 — One shared RPC secret (generate ONCE, on infra-a)

```bash
openssl rand -hex 32
```

→ Share the 64-hex-char result privately with B and C (same value everywhere, like the SST
password). It never goes into Git.

## Step 3 — Config + compose on each infra VM

Change only `NODE_IP` and `ZONE` per node; `RPC_SECRET` is the shared value from step 2.

| Node | NODE_IP | ZONE |
|---|---|---|
| infra-a | 172.16.2.10 | a |
| infra-b | 172.16.1.10 | b |
| infra-c | 172.16.3.10 | c |

```bash
cd ~/todo-garage
NODE_IP=172.16.3.10        # ← change per node
ZONE=c                     # ← change per node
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

Notes:
- `replication_factor = 3` **must be identical on all 3 nodes**.
- `rpc_public_addr` = the LAN IP, so peers never try a Tailscale 100.x address.
- `block_ram_buffer_max = "64MiB"` keeps Garage small on the 1 GB infra VMs (default 256 MiB).
- Admin API binds to localhost only → not reachable from the WAN (audit S2).
- `garage.toml` contains the secret: chmod 600, never commit it (audit S3).
- LMDB + 6 h auto-snapshots is the official default. If you do many hard power-off tests and
  see metadata corruption, `db_engine = "sqlite"` is the more crash-robust alternative.

## Step 4 — Firewalls

On each infra VM (skip if `sudo ufw status` says inactive):

```bash
sudo ufw allow from 172.16.0.0/16 to any port 3900 proto tcp
sudo ufw allow from 172.16.0.0/16 to any port 3901 proto tcp
```

On the gws: 3900–3903/tcp between sites was already planned in the nftables policy — verify
it is actually there. Quick road test from infra-c (will say "refused" until the containers
start, "succeeded" after; a **timeout** means routing/firewall):

```bash
nc -zv 172.16.2.10 3901
nc -zv 172.16.1.10 3901
```

## Step 5 — Start all 3 nodes (any order, no bootstrap ceremony)

On each infra VM:

```bash
cd ~/todo-garage
sudo docker compose up -d
sudo docker logs garage --tail 20
```

Unlike Galera there is **no bootstrap node and no start order** — Garage nodes are equal and
find each other in the next step.

## Step 6 — Connect the nodes

The image is `FROM scratch` (no shell): always use `docker exec garage /garage …`.

On **each** node, get its ID:

```bash
sudo docker exec garage /garage node id
# prints <64-hex-id>@172.16.x.10:3901
```

Then on **infra-b and infra-c**, connect to infra-a (discovery is transitive, A learns the rest):

```bash
sudo docker exec garage /garage node connect <ID_OF_A>@172.16.2.10:3901
```

Verify on any node:

```bash
sudo docker exec garage /garage status
```

Expected: 3 healthy nodes, each `NO ROLE ASSIGNED` for now.

## Step 7 — Declare the layout (on any ONE node, e.g. infra-a)

Use the short ID prefixes from `garage status`:

```bash
sudo docker exec garage /garage layout assign <ID_A> -z a -c 5G -t infra-a
sudo docker exec garage /garage layout assign <ID_B> -z b -c 5G -t infra-b
sudo docker exec garage /garage layout assign <ID_C> -z c -c 5G -t infra-c
sudo docker exec garage /garage layout show
sudo docker exec garage /garage layout apply --version 1
```

→ One zone per site is what makes Garage keep a copy in each site. `-c 5G` is the disk each
node offers (adjust to `df -h`; usable capacity ≈ 5G total with 3 copies). Read `layout show`
before applying.

## Step 8 — Bucket + access key for the app (on any ONE node)

```bash
sudo docker exec garage /garage bucket create todo-files
sudo docker exec garage /garage key create todo-app-key
sudo docker exec garage /garage bucket allow --read --write --owner todo-files --key todo-app-key
sudo docker exec garage /garage key info todo-app-key --show-secret
```

→ Note the **Key ID** (`GK…`) and **Secret key**: the app will use them in increment 6 via
Swarm secrets, never in the stack file (audit S3).

## Step 9 — Prove it works across sites

On infra-c (or any VM): `sudo apt install -y awscli`, then:

```bash
export AWS_ACCESS_KEY_ID='GK...'
export AWS_SECRET_ACCESS_KEY='...'
echo "hello from site C" > /tmp/test.txt

# write through C's endpoint
aws --endpoint-url http://172.16.3.10:3900 --region garage s3 cp /tmp/test.txt s3://todo-files/test.txt
# read the same object through A's and B's endpoints → proves cross-site replication
aws --endpoint-url http://172.16.2.10:3900 --region garage s3 cp s3://todo-files/test.txt /tmp/from-a.txt
aws --endpoint-url http://172.16.1.10:3900 --region garage s3 cp s3://todo-files/test.txt /tmp/from-b.txt
cat /tmp/from-a.txt /tmp/from-b.txt
```

Optional mini failure test (preview of scenario 3): on infra-c `sudo docker compose stop`,
then read/write via A's endpoint — it still works (2/3 zones). Restart C afterwards; it
resyncs automatically.

## Done when

- [ ] `garage status`: 3 healthy nodes, zones a/b/c, roles assigned
- [ ] `garage layout show`: version 1 applied, RF=3
- [ ] An object written via one site reads back via the other two
- [ ] `appuser` Galera account verified (step 0)

## Next increment

**6 — Traefik + the To-Do app** as a Swarm stack on the workers: app connects to Galera at
the managers' LAN IPs (3306, `appuser`), stores files in Garage (`http://172.16.x.10:3900`,
region `garage`, the key from step 8), Traefik terminates HTTPS and redirects HTTP (audit S6).
