# 00 — Absolute guide: start, run, and shut down the whole project

This is the master guide for the entire 3-site HA To-Do platform: **Galera** (database),
**Garage** (S3 object storage), the **Flask backend** on Docker Swarm, and **Traefik**
(HTTPS). It covers cold start, normal shutdown, per-site commands, and recovery.

Companion detail docs: [05-garage.md](05-garage.md), [06-backend-commands.md](06-backend-commands.md),
[07-swarm-traefik-commands.md](07-swarm-traefik-commands.md),
[07-swarm-traefik-per-site-commands.md](07-swarm-traefik-per-site-commands.md),
[SITE_C_SwarmTraefikContract.md](../../SITE_C_SwarmTraefikContract.md).

Single URL:

```text
https://todo.cluster.lan/
```

> Status when this guide was written: the shared stack is deployed and Traefik serves
> HTTPS (the file-provider fix is applied). `/healthz` returns `ok` and the app pages
> render. The remaining issue is a DB credential mismatch (HTTP 503) — fix it with
> Part 7. Gateway NAT is currently runtime-only on gw-c. The client host is **Ubuntu**.

---

## 1. Architecture and the REAL node names

Each site has 4 VMs: gw, infra, manager, worker. **Site B's Swarm nodes are named
`manager` and `worker` (NOT `manager-b`/`worker-b`)** because their hostnames were never
changed before joining Swarm. Its Garage node hostname is `infra` (tag `infra-b`).
Always use the real names below in `docker node` commands.

| Site | gw | infra (Garage) | manager (Galera) | worker (app+Traefik) | Swarm manager name | Swarm worker name |
|---|---|---|---|---|---|---|
| A | 172.16.2.1 | 172.16.2.10 | 172.16.2.11 | 172.16.2.12 | `manager-a` | `worker-a` |
| B | 172.16.1.1 | 172.16.1.10 | 172.16.1.11 | 172.16.1.12 | `manager` | `worker` |
| C | 172.16.3.1 | 172.16.3.10 | 172.16.3.11 | 172.16.3.12 | `manager-c` | `worker-c` |

Addressing notes:

```text
Site LAN:        172.16.x.0/24   (gw .1, infra .10, manager .11, worker .12)
Host-only NIC:   192.168.56.0/24 (infra-c .101, manager-c .102; verify others with ip -4 -br address)
gw-c WAN:        enp0s3 = 192.168.0.203/24, tailscale0 = 100.90.178.103
```

Components and where they live:

| Component | Runs on | Container / dir | Key facts |
|---|---|---|---|
| Galera | each manager | `galera` / `~/todo-galera` | host network, DB `app`, user `appuser@172.16.%` |
| Garage | each infra | `garage` / `~/todo-garage` | `dxflrs/garage:v2.6.0`, host network, bucket `todo-files`, key `todo-app-key`, restart unless-stopped |
| Backend app | workers (Swarm) | service `todo_app` | image `backend:<commit>`, 3 replicas, one per site |
| Traefik | workers (Swarm) | service `todo_traefik` | `traefik:v3.8.0`, global, host ports 80/443, FILE provider |
| PKI | manager-c | `~/todo-pki` | `ca.key`/`ca.crt`/`todo.key`/`todo.crt` |
| Swarm secrets | cluster | `db_password`, `secret_key`, `todo_tls_cert`, `todo_tls_key` | immutable |
| Swarm config | cluster | `traefik_dynamic_v2` | TLS + file-provider router |
| Gateway NAT | each gw | nft table `ip todo_dnat` | DNAT 80/443 → local worker |

Hard rules: never re-init/join a second Swarm; never bootstrap two Galera nodes; never
`nft flush ruleset`; preserve SSH; keep secrets out of Git.

---

## 2. Cold START (full power-on, order matters)

Boot order: **gw → infra → manager → worker**. Then bootstrap Galera, let Garage and
Swarm recover, re-add gateway NAT, verify from the client.

### 2.1 Power on the VMs

Start each site's VMs in this order: gw, infra, manager, worker. Wait for SSH on each.

### 2.2 Galera full-cluster bootstrap (ONLY when ALL three nodes were down)

Pick the node that was stopped LAST as the bootstrap node. This guide standardizes on
**manager-c** (stop it last during shutdown so `safe_to_bootstrap: 1`).

**Step A — inspect first (read-only).** The Galera compose was created on the VMs, so
confirm the real service name and which node is safe to bootstrap. On **manager-c**:

```bash
cd ~/todo-galera
ls
sudo docker compose config --services
sudo cat data/grastate.dat
```

Note the service name printed by `config --services` (often `galera`). The
`grastate.dat` line `safe_to_bootstrap: 1` means this node can safely bootstrap. If it
is `0` here, run the same `cat data/grastate.dat` on manager-a and manager-b and choose
the node with `safe_to_bootstrap: 1` (or, if all are 0 after a crash, the highest
`seqno`). Bootstrap that node instead of manager-c. **Ask before guessing if unsure.**
(`grastate.dat` is a plain file on disk, so this works whether or not the container is
running.)

**Step B — bootstrap the chosen node.** On **manager-c** (the safe node), create a
one-time override that adds the bootstrap flag. `SVC` auto-detects the service name:

```bash
cd ~/todo-galera
SVC=$(sudo docker compose config --services | head -1)
echo "bootstrapping service: $SVC"
cat > bootstrap.yaml <<EOF
services:
  $SVC:
    command: --wsrep-new-cluster
EOF
sudo docker compose -f compose.yaml -f bootstrap.yaml up -d
sleep 10
sudo docker exec galera mariadb -uroot -p -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"
```

Expected on the bootstrap node first: size 1, Primary, Synced, ON.

> If your compose already sets a `command:` with other flags, do not replace them —
> append `--wsrep-new-cluster` to that existing command in `bootstrap.yaml` instead.
> The `config --services` output and your `compose.yaml` are the source of truth.

**Step C — start the other two nodes.** On **manager-a** and **manager-b** (the site B
manager VM), one at a time:

```bash
cd ~/todo-galera
sudo docker compose up -d
sleep 10
sudo docker exec galera mariadb -uroot -p -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"
```

Expected: cluster size grows to 3, Primary, Synced, ON.

**Step D — remove the bootstrap flag on manager-c** so it runs normally next time:

```bash
cd ~/todo-galera
SVC=$(sudo docker compose config --services | head -1)
rm -f bootstrap.yaml
sudo docker compose up -d --force-recreate "$SVC"
sleep 10
sudo docker exec galera mariadb -uroot -p -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"
```

Expected: size 3, Primary, Synced, ON. **Never run `--wsrep-new-cluster` on two nodes.**

> Single VM reboot (not a full shutdown): do NOT bootstrap. Just `sudo docker compose up -d`
> in `~/todo-galera` on that node; it rejoins the running cluster automatically.

### 2.3 Garage (auto-starts)

Garage has `restart: unless-stopped`, so it comes back with Docker. Verify on each infra
(infra-a, infra-b, infra-c):

```bash
cd ~/todo-garage
sudo docker compose up -d
sudo docker exec garage /garage status
sudo docker exec garage /garage layout show
sudo docker exec garage /garage bucket info todo-files
```

Expected: 3 healthy nodes (zones a/b/c), layout version 1, bucket `todo-files` present.

### 2.4 Swarm stack (auto-recovers)

Swarm keeps the desired state; when workers rejoin, `todo_app` and `todo_traefik` restart
automatically (images are still on the workers). Verify on **manager-c**:

```bash
sudo docker node ls
sudo docker stack services todo
sudo docker service ps todo_app --no-trunc
sudo docker service ps todo_traefik --no-trunc
```

Expected: `todo_app` 3/3, `todo_traefik` 3/3. If the stack was removed, redeploy with
Part 6.3. If a task is Pending/Rejected, see Part 11.

### 2.5 Gateway NAT (runtime rules are lost on reboot — re-add)

Run on each gateway. Use the local worker IP and confirm interface names with
`ip -4 -br address` first (gw-c uses `enp0s3` + `tailscale0`).

gw-c (→ 172.16.3.12):

```bash
sudo nft -f - <<'EOF'
add table ip todo_dnat
flush table ip todo_dnat
table ip todo_dnat {
  chain pre {
    type nat hook prerouting priority dstnat; policy accept;
    iifname { "enp0s3", "tailscale0" } tcp dport { 80, 443 } counter dnat to 172.16.3.12
  }
}
EOF
sudo nft list table ip todo_dnat
```

gw-a (→ 172.16.2.12) and gw-b (→ 172.16.1.12): same block, change the `dnat to` IP and
the `iifname` set to that gateway's WAN/Tailscale interfaces. Rollback any gateway with:

```bash
sudo nft delete table ip todo_dnat
```

For boot persistence, see Part 8.2.

### 2.6 Client verify (Ubuntu host)

```bash
curl --fail --show-error --max-time 10 https://todo.cluster.lan/healthz
```

Expected: `ok`. Then open `https://todo.cluster.lan/`. If the page shows Error 503, do
Part 7.

---

## 3. Normal SHUTDOWN (avoids Galera split-brain)

Reverse order. The key rule: **stop Galera one node at a time, manager-c LAST**, so it
records `safe_to_bootstrap: 1` and is the safe bootstrap node on the next cold start.

### 3.1 Optional — stop the app cleanly

Either leave the stack (it auto-recovers on start), or remove it (then redeploy on start):

```bash
# manager-c — optional, only if you want a clean slate:
sudo docker stack rm todo
```

### 3.2 Stop the workers

On worker-a, worker (site B), worker-c:

```bash
sudo shutdown -h now
```

### 3.3 Stop Galera one at a time — manager-a, then manager-b, then manager-c LAST

On each manager, in that order:

```bash
cd ~/todo-galera
sudo docker compose stop -t 60
```

After stopping manager-c last, confirm it is the bootstrap node. `grastate.dat` is a
plain file on disk, so this works even though the container is now stopped:

```bash
sudo cat ~/todo-galera/data/grastate.dat | grep safe_to_bootstrap
```

Expected on manager-c: `safe_to_bootstrap: 1`. If it is 0 on all nodes (e.g. crash),
compare `seqno` and pick the highest before bootstrapping; ask before guessing.

### 3.4 Stop Garage on the infras

On infra-a, infra-b, infra-c:

```bash
cd ~/todo-garage
sudo docker compose stop -t 60
```

### 3.5 Power off the rest

Power off VMs in order: manager → infra → gw (workers already off). On each:

```bash
sudo shutdown -h now
```

Notes: gateway NAT runtime rules vanish at power-off (re-add on start, Part 2.5). Swarm
state, secrets, configs, images, PKI files, and the client CA/hosts entry all persist.

---

## 4. Per-site quick reference (Galera / Garage / backend)

### Site A

manager-a (172.16.2.11):

```bash
cd ~/todo-galera && sudo docker compose ps
sudo docker exec galera mariadb -uroot -p -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"
```

infra-a (172.16.2.10):

```bash
cd ~/todo-garage && sudo docker compose ps
sudo docker exec garage /garage status
```

worker-a (172.16.2.12):

```bash
sudo docker ps --filter name=todo_app
curl -sS -k --resolve todo.cluster.lan:443:127.0.0.1 https://todo.cluster.lan/healthz
```

gw-a (172.16.2.1):

```bash
sudo nft list table ip todo_dnat
```

### Site B  (Swarm nodes are `manager` and `worker`; Garage hostname is `infra`)

manager-b (172.16.1.11, Swarm node `manager`):

```bash
cd ~/todo-galera && sudo docker compose ps
sudo docker exec galera mariadb -uroot -p -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"
```

infra-b (172.16.1.10, hostname `infra`):

```bash
cd ~/todo-garage && sudo docker compose ps
sudo docker exec garage /garage status
```

worker-b (172.16.1.12, Swarm node `worker`):

```bash
sudo docker ps --filter name=todo_app
curl -sS -k --resolve todo.cluster.lan:443:127.0.0.1 https://todo.cluster.lan/healthz
```

gw-b (172.16.1.1):

```bash
sudo nft list table ip todo_dnat
```

### Site C  (also the shared deploy/PKI manager)

manager-c (172.16.3.11):

```bash
cd ~/todo-galera && sudo docker compose ps
sudo docker exec galera mariadb -uroot -p -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"
sudo docker stack services todo
ls ~/todo-pki
```

infra-c (172.16.3.10):

```bash
cd ~/todo-garage && sudo docker compose ps
sudo docker exec garage /garage status
sudo docker exec garage /garage bucket info todo-files
```

worker-c (172.16.3.12):

```bash
sudo docker ps --filter name=todo_app
curl -sS -k --resolve todo.cluster.lan:443:127.0.0.1 https://todo.cluster.lan/healthz
```

gw-c (172.16.3.1):

```bash
sudo nft list table ip todo_dnat
```

---

## 5. Build the backend image on every worker (no registry)

Run on worker-a, worker (site B), worker-c. All must build the SAME `<commit>`.

```bash
cd ~
if [ ! -d Virtualisation_Projet ]; then
  git clone https://github.com/username24092005/Virtualisation_Projet.git
fi
cd Virtualisation_Projet
git fetch origin arena/fa190166-virtualisation-projet
git checkout -B arena/fa190166-virtualisation-projet origin/arena/fa190166-virtualisation-projet

TAG=$(git rev-parse --short HEAD)
echo "building backend:$TAG"
sudo docker build -t backend:$TAG app/backend
sudo docker pull traefik:v3.8.0
sudo docker images | grep -E 'backend|traefik'
```

---

## 6. Shared deploy from manager-c

### 6.1 Preflight + site labels (note Site B worker is `worker`)

```bash
sudo docker node ls
sudo docker node update --label-add site=a worker-a
sudo docker node update --label-add site=b worker
sudo docker node update --label-add site=c worker-c
sudo docker node inspect worker-a worker worker-c --format '{{.Description.Hostname}} labels={{.Spec.Labels}}'
```

### 6.2 Secrets + config (skip any that already exist)

```bash
cd ~/Virtualisation_Projet
git fetch origin arena/fa190166-virtualisation-projet
git checkout -B arena/fa190166-virtualisation-projet origin/arena/fa190166-virtualisation-projet

# Only if missing:
read -rsp 'appuser DB password (input hidden): ' DB_PW; echo
printf '%s' "$DB_PW" | sudo docker secret create db_password -
unset DB_PW
openssl rand -hex 32 | sudo docker secret create secret_key -
sudo docker secret create todo_tls_cert ~/todo-pki/todo.crt
sudo docker secret create todo_tls_key ~/todo-pki/todo.key
sudo docker config create traefik_dynamic_v2 infra/backend/traefik-dynamic.yaml

sudo docker secret ls
sudo docker config ls
```

### 6.3 Deploy / redeploy the stack

```bash
cd ~/Virtualisation_Projet
TAG=$(git rev-parse --short HEAD)
echo "deploying backend:$TAG"
sed -i -E "s|image: backend:[^[:space:]]+|image: backend:$TAG|" infra/backend/stack.yaml
sudo docker stack deploy -c infra/backend/stack.yaml --resolve-image never todo
sleep 20
sudo docker stack services todo
sudo docker service ps todo_app --no-trunc
sudo docker service ps todo_traefik --no-trunc
```

Expected: `todo_app` 3/3, `todo_traefik` 3/3.

---

## 7. Fix the DB credential mismatch (the HTTP 503)

The app's `db_password` Swarm secret must equal the Galera `appuser` password. Read the
secret, then set the DB user to match (Galera replicates this to all nodes).

On **worker-c** (read the secret value):

```bash
APP=$(sudo docker ps -q --filter name=todo_app | head -1)
sudo docker exec "$APP" cat /run/secrets/db_password; echo
```

On **manager-c** (replace `SECRET_VALUE` with the value printed above; `-p` prompts for
the Galera root password):

```bash
sudo docker exec galera mariadb -uroot -p -e "ALTER USER 'appuser'@'172.16.%' IDENTIFIED BY 'SECRET_VALUE'; GRANT SELECT, INSERT, UPDATE, DELETE ON app.* TO 'appuser'@'172.16.%'; FLUSH PRIVILEGES; SHOW GRANTS FOR 'appuser'@'172.16.%';"
```

Verify from inside the app container on **worker-c**:

```bash
APP=$(sudo docker ps -q --filter name=todo_app | head -1)
sudo docker exec -i "$APP" python3 - <<'EOF'
import os, pymysql
pw = open(os.environ["DB_PASSWORD_FILE"]).read().strip()
for h in os.environ["DB_HOSTS"].split(","):
    try:
        c = pymysql.connect(host=h, user="appuser", password=pw, database="app", connect_timeout=3)
        cur = c.cursor(); cur.execute("SHOW TABLES"); print(h, "OK", cur.fetchall()); c.close()
    except Exception as e:
        print(h, "FAIL:", repr(e))
EOF
```

Expected: `OK` with a table list (including `notes`) on all three nodes. Then reload
`https://todo.cluster.lan/` — no redeploy needed (the app opens a connection per request).

---

## 8. Gateway NAT

### 8.1 Runtime (re-add after every reboot)

See Part 2.5. Per gateway, DNAT 80/443 to its local worker:

```text
gw-a -> 172.16.2.12
gw-b -> 172.16.1.12
gw-c -> 172.16.3.12
```

### 8.2 Boot persistence (safe, does NOT flush other rules)

First inspect (do not change anything yet):

```bash
sudo cat /etc/nftables.conf
systemctl is-enabled nftables
```

Then install a dedicated oneshot that re-applies ONLY the `todo_dnat` table at boot.
Adjust the `dnat to` IP and `iifname` set per gateway. Example for gw-c:

```bash
sudo tee /etc/todo-dnat.nft <<'EOF'
add table ip todo_dnat
flush table ip todo_dnat
table ip todo_dnat {
  chain pre {
    type nat hook prerouting priority dstnat; policy accept;
    iifname { "enp0s3", "tailscale0" } tcp dport { 80, 443 } counter dnat to 172.16.3.12
  }
}
EOF

sudo tee /etc/systemd/system/todo-dnat.service <<'EOF'
[Unit]
Description=Todo gateway DNAT 80/443 to local worker Traefik
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/sbin/nft -f /etc/todo-dnat.nft
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now todo-dnat.service
sudo nft list table ip todo_dnat
```

This never runs `flush ruleset`, so Tailscale and masquerade rules are untouched.

---

## 9. Client setup (Ubuntu host)

Copy the public CA from manager-c (host-only IP), trust it, map the single URL to a
gateway, and test. Never copy `ca.key`.

```bash
scp gw-c@192.168.56.102:todo-pki/ca.crt ./ca.crt
sudo cp ca.crt /usr/local/share/ca-certificates/todo-lab-ca.crt
sudo update-ca-certificates

sudo sed -i '/todo\.cluster\.lan/d' /etc/hosts
echo "192.168.0.203 todo.cluster.lan" | sudo tee -a /etc/hosts

curl --fail --show-error --max-time 10 https://todo.cluster.lan/healthz
```

Use the gateway IP your host can reach (gw-c `192.168.0.203`, or Tailscale
`100.90.178.103`). To test another site, change the hosts entry to that gateway's IP.

Browser trust (if a warning appears):

```bash
# Firefox: Settings -> Privacy & Security -> Certificates -> View Certificates ->
#          Authorities -> Import ca.crt -> trust for websites.
# Chrome/Chromium (NSS store):
sudo apt install -y libnss3-tools
certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n "Todo Lab CA" -i ca.crt
```

---

## 10. Verification checklist (healthy platform)

```text
[ ] Galera: size 3 / Primary / Synced / ON on all managers
[ ] Garage: 3 healthy nodes, layout v1, bucket todo-files present
[ ] Swarm: todo_app 3/3 (one per site), todo_traefik 3/3
[ ] Each worker: curl -k https://todo.cluster.lan/healthz (via 127.0.0.1) -> ok
[ ] Each gateway: nft table todo_dnat present, counter > 0 after a request
[ ] Client: curl https://todo.cluster.lan/healthz -> ok (no cert error)
[ ] Browser: https://todo.cluster.lan/ shows the task list (not Error 503)
[ ] DB: appuser password matches db_password secret (Part 7)
```

---

## 11. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `node worker-b not found` | Site B node is named `worker` | use `worker` (and `manager`) |
| Traefik HTTPS 404 | Swarm provider on workers can't list services | use FILE provider router (already in `traefik-dynamic.yaml`); redeploy Part 6.3 |
| Traefik log "not a swarm manager" | old `--providers.swarm` args | the fixed `stack.yaml` removed them; redeploy |
| App task Rejected "No such image"/"pull access denied" | image not built on that worker | run Part 5 on that worker |
| Traefik Pending "host-mode port already in use" | old task still releasing 80/443 | wait; stop-first update settles it |
| App HTTP 503 | DB password mismatch / grants | Part 7 |
| `Access denied for user 'appuser'@'172.16.x.12'` | secret ≠ DB password | Part 7 |
| Client cert warning | CA not trusted by browser | Part 9 browser trust |
| Client timeout | hosts entry points at unreachable gateway IP | use a reachable gw IP; check `todo_dnat` counter |
| Galera won't form cluster after full shutdown | wrong/no bootstrap node | Part 2.2; bootstrap the last-stopped node only |

Useful logs:

```bash
# manager-c
sudo docker service logs todo_app --tail 40
sudo docker service logs todo_traefik --tail 40
# worker (any)
sudo docker logs "$(sudo docker ps -q --filter name=todo_traefik | head -1)" --tail 40
```

---

## 12. Restart scenarios at a glance

| Scenario | What to do |
|---|---|
| One worker rebooted | power on; Swarm reschedules its tasks automatically |
| One manager rebooted | power on; `cd ~/todo-galera && sudo docker compose up -d` (NO bootstrap); Garage/Swarm auto |
| One infra rebooted | power on; Garage auto-starts; verify `garage status` |
| One gateway rebooted | power on; re-add `todo_dnat` (Part 2.5) or use the persistence service (Part 8.2) |
| Full shutdown / all VMs off | cold start Part 2 (bootstrap Galera on manager-c) |
| App code changed | build new tag on every worker (Part 5), redeploy (Part 6.3), rolling update/rollback |
