# Increment 5 — Garage: commands-only edition (per site)

Companion to [05-garage.md](05-garage.md) (explanations live there). Execute the parts in
order. Replace every placeholder before running:

| Placeholder | Value |
|---|---|
| `PASTE_THE_SHARED_64_HEX_SECRET` | the one secret generated in Part 1, identical on A/B/C |
| `<ID_A>` / `<ID_B>` / `<ID_C>` | node IDs printed by `garage node id` on each site |
| `GK...` / `PASTE_SECRET_KEY` | the app key printed in Part 5 |
| `CHANGE_ME_ROOT` / `CHANGE_ME_APP` | current lab placeholder passwords (rotate before audit) |

Node map: **A** = infra-a `172.16.2.10` zone `a` · **B** = infra-b `172.16.1.10` zone `b` ·
**C** = infra-c `172.16.3.10` zone `c`.

---

## Part 0 — Galera loose end (any ONE manager, e.g. manager-c)

```bash
sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' -e "CREATE USER IF NOT EXISTS 'appuser'@'172.16.%' IDENTIFIED BY 'CHANGE_ME_APP'; GRANT SELECT, INSERT, UPDATE, DELETE ON notes_app.* TO 'appuser'@'172.16.%';"

# Test over TCP from the manager's LAN IP (socket would connect as 'localhost', which the
# account does not allow). Use YOUR manager's IP: a=172.16.2.11, b=172.16.1.11, c=172.16.3.11
sudo docker exec galera mariadb -uappuser -p'CHANGE_ME_APP' -h 172.16.3.11 --protocol=TCP -e "SELECT COUNT(*) FROM notes_app.notes; SHOW DATABASES;"
```

Expected: the count works; `SHOW DATABASES` lists only `notes_app` + `information_schema`.
If the paste eats the `*` in `notes_app.*`, type that part by hand.

## Part 1 — Shared RPC secret (ONCE, on infra-a)

```bash
openssl rand -hex 32
```

Copy the 64-hex output. It is `RPC_SECRET` in all three site blocks below. Share privately,
never commit it.

## Part 2 — SITE A (infra-a, 172.16.2.10)

```bash
# Docker (skip if 'sudo docker --version' already works)
curl -fsSL https://get.docker.com | sudo sh
sudo docker compose version

mkdir -p ~/todo-garage && cd ~/todo-garage
sudo docker pull dxflrs/garage:v2.6.0

NODE_IP=172.16.2.10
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

# Firewall (skip if 'sudo ufw status' says inactive)
sudo ufw allow from 172.16.0.0/16 to any port 3900 proto tcp
sudo ufw allow from 172.16.0.0/16 to any port 3901 proto tcp

sudo docker compose up -d
sudo docker logs garage --tail 20
sudo docker exec garage /garage node id    # note the <ID_A>@172.16.2.10:3901 output
```

## Part 3 — SITE B (infra-b, 172.16.1.10)

```bash
# Docker (skip if 'sudo docker --version' already works)
curl -fsSL https://get.docker.com | sudo sh
sudo docker compose version

mkdir -p ~/todo-garage && cd ~/todo-garage
sudo docker pull dxflrs/garage:v2.6.0

NODE_IP=172.16.1.10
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

# Firewall (skip if 'sudo ufw status' says inactive)
sudo ufw allow from 172.16.0.0/16 to any port 3900 proto tcp
sudo ufw allow from 172.16.0.0/16 to any port 3901 proto tcp

sudo docker compose up -d
sudo docker logs garage --tail 20
sudo docker exec garage /garage node id    # note the <ID_B>@172.16.1.10:3901 output
```

## Part 4 — SITE C (infra-c, 172.16.3.10)

```bash
# Docker (skip if 'sudo docker --version' already works)
curl -fsSL https://get.docker.com | sudo sh
sudo docker compose version

mkdir -p ~/todo-garage && cd ~/todo-garage
sudo docker pull dxflrs/garage:v2.6.0

NODE_IP=172.16.3.10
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

# Firewall (skip if 'sudo ufw status' says inactive)
sudo ufw allow from 172.16.0.0/16 to any port 3900 proto tcp
sudo ufw allow from 172.16.0.0/16 to any port 3901 proto tcp

sudo docker compose up -d
sudo docker logs garage --tail 20
sudo docker exec garage /garage node id    # note the <ID_C>@172.16.3.10:3901 output
```

## Part 5 — Cluster formation (ONLY on infra-a, after all 3 nodes are up)

```bash
cd ~/todo-garage

# Mesh the nodes (replace <ID_B>/<ID_C> with the hex part of their 'node id' output)
sudo docker exec garage /garage node connect <ID_B>@172.16.1.10:3901
sudo docker exec garage /garage node connect <ID_C>@172.16.3.10:3901
sudo docker exec garage /garage status     # expect 3 healthy nodes, NO ROLE ASSIGNED

# Layout: one zone per site (ID prefixes from 'status' are enough)
sudo docker exec garage /garage layout assign <ID_A> -z a -c 5G -t infra-a
sudo docker exec garage /garage layout assign <ID_B> -z b -c 5G -t infra-b
sudo docker exec garage /garage layout assign <ID_C> -z c -c 5G -t infra-c
sudo docker exec garage /garage layout show
sudo docker exec garage /garage layout apply --version 1

# Bucket + access key for the app
sudo docker exec garage /garage bucket create todo-files
sudo docker exec garage /garage key create todo-app-key
sudo docker exec garage /garage bucket allow --read --write --owner todo-files --key todo-app-key
sudo docker exec garage /garage key info todo-app-key --show-secret
# Save the Key ID (GK...) and Secret key privately — the app uses them in increment 6
```

## Part 6 — Verification (any VM, e.g. infra-c)

```bash
sudo apt-get update && sudo apt-get install -y awscli
export AWS_ACCESS_KEY_ID='GK...'
export AWS_SECRET_ACCESS_KEY='PASTE_SECRET_KEY'

echo "hello from site C" > /tmp/test.txt
# Write through C, read back through A and B → proves 3-site replication
aws --endpoint-url http://172.16.3.10:3900 --region garage s3 cp /tmp/test.txt s3://todo-files/test.txt
aws --endpoint-url http://172.16.2.10:3900 --region garage s3 cp s3://todo-files/test.txt /tmp/from-a.txt
aws --endpoint-url http://172.16.1.10:3900 --region garage s3 cp s3://todo-files/test.txt /tmp/from-b.txt
cat /tmp/from-a.txt /tmp/from-b.txt        # both must print "hello from site C"

sudo docker exec garage /garage status     # 3 healthy nodes, zones a/b/c, roles assigned
```

## Part 7 — Daily operations (each infra VM)

```bash
cd ~/todo-garage
sudo docker compose stop        # before powering the VM off (clean stop)
sudo docker compose up -d       # after boot — re-meshes automatically, NO bootstrap ceremony
sudo docker exec garage /garage status
```

## Done when

- [ ] Part 0: `appuser` sees only `notes_app`
- [ ] `garage status`: 3 healthy nodes, zones a/b/c, roles assigned
- [ ] `garage layout show`: version 1, replication factor 3
- [ ] Part 6: object written via C reads back via A and B
- [ ] No secret committed to Git
