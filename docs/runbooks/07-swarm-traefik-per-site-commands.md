# Increment 6 — Shared Swarm + Traefik: per-site commands-only edition

Another version of [07-swarm-traefik-commands.md](07-swarm-traefik-commands.md), grouped
by site and machine. Explanations live in
[SITE_C_SwarmTraefikContract.md](../../SITE_C_SwarmTraefikContract.md). For starting and
shutting down the WHOLE project (Galera + Garage + backend + gateways + client), use the
master guide [00-absolute-guide.md](00-absolute-guide.md).

Run the shared manager-c parts once, then the worker build for each site, then deploy,
then the per-site verification/gateway/client parts. Stop and paste output if a part
fails. If a part already succeeded, skip it on rerun.

> **Live-verified corrections (already applied in the repo):**
> - **Site B's Swarm nodes are named `manager` and `worker`** (not `manager-b`/`worker-b`).
>   The site B worker VM is still reached at `172.16.1.12`, but `docker node` commands use
>   `worker`. Its Garage hostname is `infra` (tag `infra-b`).
> - **Traefik uses the FILE provider, not the Swarm provider.** Traefik runs on workers,
>   which cannot list Swarm services ("This node is not a swarm manager"). The router and
>   backend service live in `infra/backend/traefik-dynamic.yaml`; the stack no longer mounts
>   the Docker socket or passes `--providers.swarm*`.
> - **The Traefik config is named `traefik_dynamic_v2`** (Swarm configs are immutable, so the
>   fixed file was published under a new name). If you change the dynamic file again, bump
>   to `_v3` and update `stack.yaml` to match.
> - **The client host is Ubuntu.** Ubuntu client blocks are given per site; Windows
>   PowerShell blocks are kept as an optional alternative.

Contract:

```text
Hostname:        todo.cluster.lan  (single URL https://todo.cluster.lan/)
TLS:             mini CA + one signed certificate; import CA once per client
Image:           build the same backend:<commit> tag on every worker (no registry)
DB failover:     DB_HOSTS=172.16.2.11,172.16.1.11,172.16.3.11
Placement:       one app replica per worker/site via node.labels.site
Secrets:         Swarm secrets db_password, secret_key, todo_tls_cert, todo_tls_key
Ingress:         gateway NAT forwards 443 -> local worker Traefik (single URL)
```

Hard rules: do **not** re-init/join Swarm, do **not** bootstrap Galera, do **not**
`nft flush ruleset`, do **not** change Galera/Garage. Preserve SSH access.

| Placeholder | Value |
|---|---|
| appuser DB password | entered privately at hidden prompt; never paste/commit |
| `<commit>` | short commit hash printed by `git rev-parse --short HEAD` |
| gateway reachable IP | re-verify from the Ubuntu host; gw-c is `192.168.0.203` (or Tailscale `100.90.178.103`) |
| manager-c reachable IP | host-only `192.168.56.102` for copying `ca.crt` via scp |
| Ubuntu username | printed by `whoami` on that VM (e.g. `gw-c`) |

Node map (note the Swarm node names — Site B uses `manager`/`worker`):

| Site | manager IP | worker IP | gateway IP | worker Traefik | Swarm manager node | Swarm worker node |
|---|---|---|---|---|---|---|
| A | 172.16.2.11 | 172.16.2.12 | 172.16.2.1 | 172.16.2.12:443 | `manager-a` | `worker-a` |
| B | 172.16.1.11 | 172.16.1.12 | 172.16.1.1 | 172.16.1.12:443 | `manager` | `worker` |
| C | 172.16.3.11 | 172.16.3.12 | 172.16.3.1 | 172.16.3.12:443 | `manager-c` | `worker-c` |

---

## Shared Part S1 — manager-c: preflight, labels, mini CA, secrets/config

### S1.1 Read-only Swarm preflight

```bash
hostname
sudo docker node ls
sudo docker service ls
sudo docker network ls
sudo docker secret ls
sudo docker config ls
sudo docker node inspect worker-a worker worker-c \
  --format '{{.Description.Hostname}} role={{.Spec.Role}} availability={{.Spec.Availability}} labels={{.Spec.Labels}}'
sudo docker network ls --filter driver=overlay --format '{{.Name}}' | while read -r net; do
  echo "--- overlay network: $net"
  sudo docker network inspect "$net" --format 'options={{json .Options}}'
done
```

Expected: 3 managers + 3 workers Ready; no conflicting `todo` stack. Paste before continuing.

### S1.2 Label workers by site

```bash
sudo docker node update --label-add site=a worker-a
sudo docker node update --label-add site=b worker
sudo docker node update --label-add site=c worker-c
sudo docker node inspect worker-a worker worker-c --format '{{.Description.Hostname}} labels={{.Spec.Labels}}'
```

Expected: `site:a`, `site:b`, `site:c`.

### S1.3 Mini CA + one signed certificate

```bash
mkdir -p ~/todo-pki && cd ~/todo-pki

openssl genrsa -out ca.key 4096
openssl req -x509 -new -nodes -key ca.key -sha256 -days 3650 -out ca.crt \
  -subj "/CN=Todo Lab CA"

openssl genrsa -out todo.key 2048
openssl req -new -key todo.key -out todo.csr -subj "/CN=todo.cluster.lan"
printf "subjectAltName=DNS:todo.cluster.lan\n" > san.ext
openssl x509 -req -in todo.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out todo.crt -days 825 -sha256 -extfile san.ext

openssl verify -CAfile ca.crt todo.crt
chmod 600 ca.key todo.key
```

Expected: `todo.crt: OK`. Keep `ca.key` private. Distribute only `ca.crt` to clients.

### S1.4 Swarm secrets + Traefik config

```bash
cd ~/Virtualisation_Projet
git fetch origin arena/fa190166-virtualisation-projet
git checkout -B arena/fa190166-virtualisation-projet origin/arena/fa190166-virtualisation-projet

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

Expected: four secrets and one config (`traefik_dynamic_v2`) listed. Never paste secret
values. If `traefik_dynamic_v2` already exists from a previous run, skip its create line
(Swarm configs are immutable; to change the file, publish `traefik_dynamic_v3` and update
`stack.yaml`).

---

## Site A — worker-a: build the shared image tag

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

Expected: `backend:<commit>` and `traefik:v3.8.0` present. Record `<commit>`.

## Site B — worker-b (Swarm node `worker`, 172.16.1.12): build the shared image tag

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

Expected: same `<commit>` as worker-a.

## Site C — worker-c: build the shared image tag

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

Expected: same `<commit>` as worker-a and worker-b.

---

## Shared Part S2 — manager-c: deploy the shared stack

```bash
cd ~/Virtualisation_Projet
git fetch origin arena/fa190166-virtualisation-projet
git checkout -B arena/fa190166-virtualisation-projet origin/arena/fa190166-virtualisation-projet

TAG=$(git rev-parse --short HEAD)
echo "deploying backend:$TAG"
sed -i -E "s|image: backend:[^[:space:]]+|image: backend:$TAG|" infra/backend/stack.yaml

sudo docker stack deploy -c infra/backend/stack.yaml --resolve-image never todo

sudo docker stack services todo
sudo docker stack ps todo
sudo docker service ps todo_app --no-trunc
sudo docker service ps todo_traefik --no-trunc
```

Expected: `todo_app` 3/3 replicas, one per worker; `todo_traefik` global 3/3 on workers.
If a task is Pending/Rejected, paste `sudo docker service ps todo_app --no-trunc`.

---

## Site A — worker-a: local Traefik HTTPS/redirect check

```bash
hostname
curl -sS -k --resolve todo.cluster.lan:443:127.0.0.1 https://todo.cluster.lan/healthz
curl -sS -I --resolve todo.cluster.lan:80:127.0.0.1 http://todo.cluster.lan/ | head -5
```

Expected: `ok`; HTTP returns 301/308 to `https://todo.cluster.lan/`. `-k` is only for
local worker testing; clients verify the lab CA.

## Site A — gw-a: direct worker check + NAT preflight

```bash
whoami
ip -4 -br address
curl -sS -k --resolve todo.cluster.lan:443:172.16.2.12 https://todo.cluster.lan/healthz
sudo nft list ruleset
```

Expected: `ok` from gw-a to worker-a Traefik. Paste `nft list ruleset` before adding NAT.
Do **not** flush. The next step adds 80/443 DNAT to `172.16.2.12` around existing rules.

## Site A — gw-a: add 80/443 DNAT to worker-a (own table, no flush)

Confirm the WAN/Tailscale interface names from `ip -4 -br address` above, then:

```bash
sudo nft -f - <<'EOF'
add table ip todo_dnat
flush table ip todo_dnat
table ip todo_dnat {
  chain pre {
    type nat hook prerouting priority dstnat; policy accept;
    iifname { "enp0s3", "tailscale0" } tcp dport { 80, 443 } counter dnat to 172.16.2.12
  }
}
EOF
sudo nft list table ip todo_dnat
```

Expected: the `todo_dnat` table with a DNAT rule to `172.16.2.12`. This is runtime-only;
for boot persistence see [00-absolute-guide.md](00-absolute-guide.md) Part 8.2. Rollback:
`sudo nft delete table ip todo_dnat`.

## Site A — Ubuntu host: trust CA, single URL, verify (after gw-a NAT)

Run on the Ubuntu client host. Replace the gateway IP with a reachable gw-a IP.

```bash
scp gw-c@192.168.56.102:todo-pki/ca.crt ./ca.crt
sudo cp ca.crt /usr/local/share/ca-certificates/todo-lab-ca.crt
sudo update-ca-certificates

sudo sed -i '/todo\.cluster\.lan/d' /etc/hosts
echo "GATEWAY_A_IP todo.cluster.lan" | sudo tee -a /etc/hosts

curl --fail --show-error --max-time 10 https://todo.cluster.lan/healthz
```

Expected: `ok`, no certificate error. Open `https://todo.cluster.lan/`. For browser trust
see [00-absolute-guide.md](00-absolute-guide.md) Part 9.

## Site A — Windows PowerShell (optional alternative): trust CA, single URL, verify

Run PowerShell **as Administrator**. If the CA is already imported, skip certutil.

```powershell
$Manager = Read-Host 'Enter reachable manager-c IP for copying ca.crt'
$ManagerUser = Read-Host 'Enter manager-c Ubuntu username'
scp "${ManagerUser}@${Manager}:todo-pki/ca.crt" .
certutil -addstore -f Root ca.crt

$Gateway = Read-Host 'Enter reachable gw-a IP'
$HostsFile = "$env:SystemRoot\System32\drivers\etc\hosts"
(Get-Content $HostsFile) | Where-Object { $_ -notmatch 'todo\.cluster\.lan' } | Set-Content $HostsFile
Add-Content $HostsFile "$Gateway todo.cluster.lan"

curl.exe --fail --show-error --max-time 10 https://todo.cluster.lan/healthz
```

Browser URL:

```text
https://todo.cluster.lan/
```

Expected: `ok`, no certificate warning after CA import. If NAT is not ready, this fails;
complete the gw-a NAT step first.

---

## Site B — worker-b (Swarm node `worker`): local Traefik HTTPS/redirect check

```bash
hostname
curl -sS -k --resolve todo.cluster.lan:443:127.0.0.1 https://todo.cluster.lan/healthz
curl -sS -I --resolve todo.cluster.lan:80:127.0.0.1 http://todo.cluster.lan/ | head -5
```

Expected: `ok`; HTTP redirect to HTTPS.

## Site B — gw-b: direct worker check + NAT preflight

```bash
whoami
ip -4 -br address
curl -sS -k --resolve todo.cluster.lan:443:172.16.1.12 https://todo.cluster.lan/healthz
sudo nft list ruleset
```

Expected: `ok`. Paste `nft list ruleset` before adding NAT. Do **not** flush. Next step
adds 80/443 DNAT to `172.16.1.12` around existing rules.

## Site B — gw-b: add 80/443 DNAT to worker-b (own table, no flush)

Confirm the WAN/Tailscale interface names from `ip -4 -br address` above, then:

```bash
sudo nft -f - <<'EOF'
add table ip todo_dnat
flush table ip todo_dnat
table ip todo_dnat {
  chain pre {
    type nat hook prerouting priority dstnat; policy accept;
    iifname { "enp0s3", "tailscale0" } tcp dport { 80, 443 } counter dnat to 172.16.1.12
  }
}
EOF
sudo nft list table ip todo_dnat
```

Expected: the `todo_dnat` table with a DNAT rule to `172.16.1.12`. Runtime-only; for boot
persistence see [00-absolute-guide.md](00-absolute-guide.md) Part 8.2. Rollback:
`sudo nft delete table ip todo_dnat`.

## Site B — Ubuntu host: trust CA, single URL, verify (after gw-b NAT)

Run on the Ubuntu client host. Replace the gateway IP with a reachable gw-b IP.

```bash
scp gw-c@192.168.56.102:todo-pki/ca.crt ./ca.crt
sudo cp ca.crt /usr/local/share/ca-certificates/todo-lab-ca.crt
sudo update-ca-certificates

sudo sed -i '/todo\.cluster\.lan/d' /etc/hosts
echo "GATEWAY_B_IP todo.cluster.lan" | sudo tee -a /etc/hosts

curl --fail --show-error --max-time 10 https://todo.cluster.lan/healthz
```

Expected: `ok`, no certificate error. This points the single URL at gw-b; change the hosts
entry to test another gateway.

## Site B — Windows PowerShell (optional alternative): trust CA, single URL, verify

Run PowerShell **as Administrator**. If the CA is already imported, skip certutil.

```powershell
$Manager = Read-Host 'Enter reachable manager-c IP for copying ca.crt'
$ManagerUser = Read-Host 'Enter manager-c Ubuntu username'
scp "${ManagerUser}@${Manager}:todo-pki/ca.crt" .
certutil -addstore -f Root ca.crt

$Gateway = Read-Host 'Enter reachable gw-b IP'
$HostsFile = "$env:SystemRoot\System32\drivers\etc\hosts"
(Get-Content $HostsFile) | Where-Object { $_ -notmatch 'todo\.cluster\.lan' } | Set-Content $HostsFile
Add-Content $HostsFile "$Gateway todo.cluster.lan"

curl.exe --fail --show-error --max-time 10 https://todo.cluster.lan/healthz
```

Browser URL:

```text
https://todo.cluster.lan/
```

Expected: `ok`, no certificate warning. This points the single URL at gw-b; change the
hosts entry to test another gateway.

---

## Site C — worker-c: local Traefik HTTPS/redirect check

```bash
hostname
curl -sS -k --resolve todo.cluster.lan:443:127.0.0.1 https://todo.cluster.lan/healthz
curl -sS -I --resolve todo.cluster.lan:80:127.0.0.1 http://todo.cluster.lan/ | head -5
```

Expected: `ok`; HTTP redirect to HTTPS.

## Site C — gw-c: direct worker check + NAT preflight

```bash
whoami
ip -4 -br address
curl -sS -k --resolve todo.cluster.lan:443:172.16.3.12 https://todo.cluster.lan/healthz
sudo nft list ruleset
```

Expected: `ok`. Paste `nft list ruleset` before adding NAT. Do **not** flush. Next step
adds 80/443 DNAT to `172.16.3.12` around existing rules.

## Site C — gw-c: add 80/443 DNAT to worker-c (own table, no flush)

gw-c WAN is `enp0s3` (192.168.0.203) and `tailscale0` (100.90.178.103). Confirm with
`ip -4 -br address`, then:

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

Expected: the `todo_dnat` table with a DNAT rule to `172.16.3.12`. Runtime-only; for boot
persistence see [00-absolute-guide.md](00-absolute-guide.md) Part 8.2. Rollback:
`sudo nft delete table ip todo_dnat`.

## Site C — Ubuntu host: trust CA, single URL, verify (after gw-c NAT)

Run on the Ubuntu client host (`kassis@KASSIS`). gw-c is reachable at `192.168.0.203`.

```bash
scp gw-c@192.168.56.102:todo-pki/ca.crt ./ca.crt
sudo cp ca.crt /usr/local/share/ca-certificates/todo-lab-ca.crt
sudo update-ca-certificates

sudo sed -i '/todo\.cluster\.lan/d' /etc/hosts
echo "192.168.0.203 todo.cluster.lan" | sudo tee -a /etc/hosts

curl --fail --show-error --max-time 10 https://todo.cluster.lan/healthz
```

Expected: `ok`, no certificate error. Open `https://todo.cluster.lan/`. If the page shows
Error 503, fix the DB credential mismatch with [00-absolute-guide.md](00-absolute-guide.md)
Part 7. For browser trust see Part 9.

## Site C — Windows PowerShell (optional alternative): trust CA, single URL, verify

Run PowerShell **as Administrator**. If the CA is already imported, skip certutil.

```powershell
$Manager = Read-Host 'Enter reachable manager-c IP for copying ca.crt'
$ManagerUser = Read-Host 'Enter manager-c Ubuntu username'
scp "${ManagerUser}@${Manager}:todo-pki/ca.crt" .
certutil -addstore -f Root ca.crt

$Gateway = Read-Host 'Enter reachable gw-c IP'
$HostsFile = "$env:SystemRoot\System32\drivers\etc\hosts"
(Get-Content $HostsFile) | Where-Object { $_ -notmatch 'todo\.cluster\.lan' } | Set-Content $HostsFile
Add-Content $HostsFile "$Gateway todo.cluster.lan"

curl.exe --fail --show-error --max-time 10 https://todo.cluster.lan/healthz
```

Browser URL:

```text
https://todo.cluster.lan/
```

Expected: `ok`, no certificate warning. This points the single URL at gw-c.

---

## Shared Part S3 — manager-c: rolling update + rollback (scenario 6)

After a new commit exists, build the new tag on **every worker** using the Site A/B/C
worker build blocks above. Then on manager-c:

```bash
cd ~/Virtualisation_Projet
git fetch origin arena/fa190166-virtualisation-projet
git checkout -B arena/fa190166-virtualisation-projet origin/arena/fa190166-virtualisation-projet

NEW_TAG=$(git rev-parse --short HEAD)
echo "rolling update to backend:$NEW_TAG"
sed -i -E "s|image: backend:[^[:space:]]+|image: backend:$NEW_TAG|" infra/backend/stack.yaml
sudo docker stack deploy -c infra/backend/stack.yaml --resolve-image never todo
sudo docker service ps todo_app
```

Rollback:

```bash
sudo docker service rollback todo_app
sudo docker service ps todo_app
```

Expected: start-first rolling update; rollback returns to the previous task set.

---

## Site A — worker-a: optional cleanup of temporary backend

```bash
sudo docker rm -f todo-backend-dev
sudo docker image rm todo-backend:pr6
```

## Site B — worker-b: optional cleanup of temporary backend

```bash
sudo docker rm -f todo-backend-dev
sudo docker image rm todo-backend:pr6
```

## Site C — worker-c: optional cleanup of temporary backend

```bash
sudo docker rm -f todo-backend-dev
sudo docker image rm todo-backend:pr6
```

Expected: temporary container/image removed. Galera, Garage, Swarm, and the static
preview are untouched.
