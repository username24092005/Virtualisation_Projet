# Increment 6 — Shared Swarm + Traefik: commands-only edition

Per-site grouped version:
[07-swarm-traefik-per-site-commands.md](07-swarm-traefik-per-site-commands.md).
To start/shut down the WHOLE project (Galera + Garage + backend + gateways + client), use
the master guide [00-absolute-guide.md](00-absolute-guide.md).

Companion to [SITE_C_SwarmTraefikContract.md](../../SITE_C_SwarmTraefikContract.md).
This deploys the **one shared HA app** behind Traefik with HTTPS, replacing the three
temporary worker backends. Run parts in order; stop and paste output if a part fails.

> **Live-verified corrections (already applied in the repo):** Site B's Swarm nodes are
> named `manager` and `worker` (not `manager-b`/`worker-b`); Traefik uses the FILE provider
> (router/service in `traefik-dynamic.yaml`, no Docker socket, no `--providers.swarm*`)
> because workers cannot list Swarm services; the Traefik config is named
> `traefik_dynamic_v2` (configs are immutable — bump to `_v3` to change it again); the
> client host is Ubuntu (Linux client commands are primary, Windows optional).

Agreed contract:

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
| `CHANGE_ME_ROOT` | current lab Galera root password (rotate before audit) |
| appuser DB password | entered privately at hidden prompt; never paste/commit |
| `<commit>` | short commit hash you build, e.g. `backend:abc1234` |
| gateway reachable IP | re-verify; do not assume historical WAN/Tailscale IPs |

Node map: A manager 172.16.2.11 / worker 172.16.2.12 / gw 172.16.2.1 ·
B 172.16.1.11 / 172.16.1.12 / 172.16.1.1 · C 172.16.3.11 / 172.16.3.12 / 172.16.3.1.
Swarm node names: A `manager-a`/`worker-a` · B `manager`/`worker` · C `manager-c`/`worker-c`.

---

## Part 0 — manager-c: read-only Swarm preflight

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

Expected: 3 managers + 3 workers Ready; no conflicting `todo` stack; note whether workers
already have `site` labels. Paste this before continuing.

## Part 1 — manager-c: label workers by site (skip labels already present)

```bash
sudo docker node update --label-add site=a worker-a
sudo docker node update --label-add site=b worker
sudo docker node update --label-add site=c worker-c
sudo docker node inspect worker-a worker worker-c --format '{{.Description.Hostname}} labels={{.Spec.Labels}}'
```

Expected: each worker shows `site:a` / `site:b` / `site:c`.

## Part 2 — manager-c: mini CA + one signed certificate (~6 commands)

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

Expected: `todo.crt: OK`. Keep `ca.key` private; only `ca.crt` is distributed to clients.

## Part 3 — manager-c: create Swarm secrets + Traefik config

```bash
cd ~/Virtualisation_Projet
git fetch origin arena/fa190166-virtualisation-projet
git checkout arena/fa190166-virtualisation-projet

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

Expected: secrets `db_password`, `secret_key`, `todo_tls_cert`, `todo_tls_key` and config
`traefik_dynamic_v2` listed. Never paste the secret values. If `traefik_dynamic_v2` already
exists, skip its create line (configs are immutable; publish `traefik_dynamic_v3` and update
`stack.yaml` to change the file again).

## Part 4 — worker-a AND worker-b AND worker-c: build the same image tag

Run this identical block on **each** worker. All must build the same `<commit>`.

```bash
cd ~
if [ ! -d Virtualisation_Projet ]; then
  git clone https://github.com/username24092005/Virtualisation_Projet.git
fi
cd Virtualisation_Projet
git fetch origin arena/fa190166-virtualisation-projet
git checkout arena/fa190166-virtualisation-projet

TAG=$(git rev-parse --short HEAD)
echo "building backend:$TAG"
sudo docker build -t backend:$TAG app/backend
sudo docker pull traefik:v3.8.0
sudo docker images | grep -E 'backend|traefik'
```

Expected: `backend:<commit>` and `traefik:v3.8.0` present on every worker. Confirm the
`<commit>` is identical on all three workers and on manager-c.

## Part 5 — manager-c: point the stack at the built tag and deploy

```bash
cd ~/Virtualisation_Projet
TAG=$(git rev-parse --short HEAD)
echo "deploying backend:$TAG"
sed -i -E "s|image: backend:[^[:space:]]+|image: backend:$TAG|" infra/backend/stack.yaml

sudo docker stack deploy -c infra/backend/stack.yaml --resolve-image never todo

sudo docker stack services todo
sudo docker stack ps todo
```

Expected: `todo_traefik` global (3/3 on workers) and `todo_app` 3/3 replicas, one per
worker. If a task is Pending, check `sudo docker service ps todo_app --no-trunc`.

## Part 6 — manager-c / worker-c: verify HTTPS and redirect locally

On worker-c (Traefik listens on the worker's 443):

```bash
curl --fail --show-error --cacert ~/todo-pki/todo.crt -I https://127.0.0.1/ -H 'Host: todo.cluster.lan' --resolve todo.cluster.lan:443:127.0.0.1
curl --fail --show-error --cacert ~/todo-pki/todo.crt https://todo.cluster.lan/healthz --resolve todo.cluster.lan:443:127.0.0.1
curl -s -I http://todo.cluster.lan/ --resolve todo.cluster.lan:80:127.0.0.1 | head -5
```

Expected: HTTPS 200 with the lab CA; `/healthz` returns `ok`; HTTP returns a 301/308
redirect to `https://todo.cluster.lan/`. (Copy `ca.crt` to the worker first if needed,
or run the curl from manager-c with `--resolve todo.cluster.lan:443:172.16.3.12`.)

## Part 7 — client: trust the CA and map the single URL

Copy `ca.crt` from manager-c to the client securely, then:

Windows (admin PowerShell):

```powershell
certutil -addstore -f Root ca.crt
Add-Content C:\Windows\System32\drivers\etc\hosts "<gw-c-reachable-ip> todo.cluster.lan"
```

Linux client:

```bash
sudo cp ca.crt /usr/local/share/ca-certificates/todo-lab-ca.crt
sudo update-ca-certificates
echo "<gw-c-reachable-ip> todo.cluster.lan" | sudo tee -a /etc/hosts
```

Browser URL (single URL, no port):

```text
https://todo.cluster.lan/
```

Note: a single hosts entry points at one gateway (start with gw-c). URL-level failover
across sites needs DNS with multiple A records; that is handled in the real-WAN increment.

## Part 8 — gw-c: gateway NAT 443 -> worker Traefik (preflight first)

First inspect the existing ruleset (read-only). Do NOT flush.

```bash
sudo nft list ruleset
```

Paste the output. Then add the DNAT in its OWN table (never `flush ruleset`, so Tailscale
and masquerade rules stay intact). Confirm interface names with `ip -4 -br address`
(gw-c WAN `enp0s3`, Tailscale `tailscale0`):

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

The goal:

```text
WAN tcp dport 443 -> DNAT 172.16.3.12:443   (worker-c Traefik)
WAN tcp dport 80  -> DNAT 172.16.3.12:80    (for the HTTP->HTTPS redirect)
```

Repeat on gw-a (change `dnat to 172.16.2.12`) and gw-b (`dnat to 172.16.1.12`) so each site
serves the same URL through its own gateway. These rules are runtime-only; for boot
persistence see [00-absolute-guide.md](00-absolute-guide.md) Part 8.2. Rollback any gateway:
`sudo nft delete table ip todo_dnat`.

## Part 9 — manager-c: rolling update + rollback (scenario 6)

Build a new tag on every worker (Part 4 with a new commit), then on manager-c:

```bash
cd ~/Virtualisation_Projet
NEW_TAG=$(git rev-parse --short HEAD)
sed -i "s|image: backend:.*|image: backend:$NEW_TAG|" infra/backend/stack.yaml
sudo docker stack deploy -c infra/backend/stack.yaml --resolve-image never todo
sudo docker service ps todo_app
```

To roll back to the previous image:

```bash
sudo docker service rollback todo_app
sudo docker service ps todo_app
```

Expected: start-first rolling update; rollback returns to the previous task set.

## Part 10 — worker-a/b/c: optional cleanup of the temporary backend

Only after the shared Swarm app is verified:

```bash
sudo docker rm -f todo-backend-dev
sudo docker image rm todo-backend:pr6
```

Expected: temporary container/image removed. Galera, Garage, Swarm, and the static
preview are untouched.
