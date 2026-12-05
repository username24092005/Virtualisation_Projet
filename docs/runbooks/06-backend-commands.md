# Increment 6 — Backend: commands-only edition (per site)

Companion to [SITE_C_BackendTasksCrud.md](../../SITE_C_BackendTasksCrud.md). This is the
commands-only version for the **DB-only tasks backend live prerequisite check and
temporary worker test**. It is not a full project rebuild and not the final Swarm/Traefik
deployment.

Run the parts in order. Stop and paste output if a part fails. Do **not** run Swarm
init/join, Galera bootstrap, firewall flush, or Garage layout commands here.

Source: PR #6, fetched by `git fetch origin pull/6/head`.

| Placeholder | Value |
|---|---|
| `CHANGE_ME_ROOT` | current lab Galera root password (rotate before audit) |
| appuser DB password | entered privately at the hidden prompt; never paste/commit it |
| gateway WAN/Tailscale IP | reachable from Windows; re-verify, do not assume historical IPs |
| gateway Ubuntu username | printed by `whoami` on that gateway |

Node map:

| Site | manager | infra | worker | gateway | worker backend port | Windows local port |
|---|---|---|---|---|---|---|
| A | 172.16.2.11 | 172.16.2.10 | 172.16.2.12 | 172.16.2.1 | 8081 | 18083 |
| B | 172.16.1.11 | 172.16.1.10 | 172.16.1.12 | 172.16.1.1 | 8081 | 18084 |
| C | 172.16.3.11 | 172.16.3.10 | 172.16.3.12 | 172.16.3.1 | 8081 | 18085 |

---

## Part 1 — manager-a: Galera/app prerequisites

```bash
hostname

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT id, username, role FROM app.users WHERE username IN ('alice','bob');"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW GRANTS FOR 'appuser'@'172.16.%';"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='app' AND TABLE_NAME='notes' AND COLUMN_NAME='done';"

read -rsp 'appuser password (input hidden): ' APP_PW; echo
sudo docker exec galera mariadb -uappuser -p"$APP_PW" -h 172.16.2.11 --protocol=TCP \
  -e "SELECT COUNT(*) AS notes_count FROM app.notes; SHOW DATABASES;"
unset APP_PW
```

Expected: Galera size 3 / Primary / Synced / ON; one row each for alice and bob;
`app.*` grants; `done tinyint(1) NO 0`; TCP count works; `SHOW DATABASES` normally
`information_schema` and `app`. If alice/bob are missing, stop before Part 3.

## Part 2 — manager-b: Galera/app prerequisites

```bash
hostname

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT id, username, role FROM app.users WHERE username IN ('alice','bob');"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW GRANTS FOR 'appuser'@'172.16.%';"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='app' AND TABLE_NAME='notes' AND COLUMN_NAME='done';"

read -rsp 'appuser password (input hidden): ' APP_PW; echo
sudo docker exec galera mariadb -uappuser -p"$APP_PW" -h 172.16.1.11 --protocol=TCP \
  -e "SELECT COUNT(*) AS notes_count FROM app.notes; SHOW DATABASES;"
unset APP_PW
```

Expected: same as Part 1.

## Part 3 — manager-c: Galera/app prerequisites

```bash
hostname

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW STATUS WHERE Variable_name IN ('wsrep_cluster_size','wsrep_cluster_status','wsrep_local_state_comment','wsrep_ready');"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT id, username, role FROM app.users WHERE username IN ('alice','bob');"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SHOW GRANTS FOR 'appuser'@'172.16.%';"

sudo docker exec galera mariadb -uroot -p'CHANGE_ME_ROOT' \
  -e "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='app' AND TABLE_NAME='notes' AND COLUMN_NAME='done';"

read -rsp 'appuser password (input hidden): ' APP_PW; echo
sudo docker exec galera mariadb -uappuser -p"$APP_PW" -h 172.16.3.11 --protocol=TCP \
  -e "SELECT COUNT(*) AS notes_count FROM app.notes; SHOW DATABASES;"
unset APP_PW
```

Expected: same as Part 1.

---

## Part 4 — infra-a: Garage evidence (optional before uploads)

```bash
hostname
sudo docker exec garage /garage status
sudo docker exec garage /garage layout show
sudo docker exec garage /garage bucket info todo-files
```

Expected: three healthy nodes, zones a/b/c, applied layout, bucket visible. Do not paste
secret keys. Uploads are deferred; this part is evidence only.

## Part 5 — infra-b: Garage evidence (optional before uploads)

```bash
hostname
sudo docker exec garage /garage status
sudo docker exec garage /garage layout show
sudo docker exec garage /garage bucket info todo-files
```

Expected: same as Part 4.

## Part 6 — infra-c: Garage evidence (optional before uploads)

```bash
hostname
sudo docker exec garage /garage status
sudo docker exec garage /garage layout show
sudo docker exec garage /garage bucket info todo-files
```

Expected: same as Part 4.

---

## Part 7 — worker-a: build and run temporary backend

```bash
cd ~
if [ ! -d Virtualisation_Projet ]; then
  git clone https://github.com/username24092005/Virtualisation_Projet.git
fi
cd Virtualisation_Projet
git fetch origin pull/6/head
git checkout FETCH_HEAD

cd app/backend
sudo docker build -t todo-backend:pr6 .

sudo docker rm -f todo-backend-dev 2>/dev/null || true
read -rsp 'appuser DB password (input hidden): ' DB_PASSWORD; echo
sudo docker run -d --name todo-backend-dev --restart unless-stopped -p 8081:8000 \
  -e DB_HOST=172.16.2.11 -e DB_PORT=3306 -e DB_USER=appuser -e DB_NAME=app \
  -e DB_PASSWORD="$DB_PASSWORD" -e SECRET_KEY="$(openssl rand -hex 32)" \
  todo-backend:pr6
unset DB_PASSWORD

sudo docker ps --filter name=todo-backend-dev
curl --fail --show-error --connect-timeout 5 http://127.0.0.1:8081/healthz
sudo docker exec todo-backend-dev python smoke.py
sudo docker logs --tail 20 todo-backend-dev
```

Expected: container running; health output `ok`; smoke output
`PASS: health, select, create, list, toggle, ownership, delete`.

## Part 8 — worker-b: build and run temporary backend

```bash
cd ~
if [ ! -d Virtualisation_Projet ]; then
  git clone https://github.com/username24092005/Virtualisation_Projet.git
fi
cd Virtualisation_Projet
git fetch origin pull/6/head
git checkout FETCH_HEAD

cd app/backend
sudo docker build -t todo-backend:pr6 .

sudo docker rm -f todo-backend-dev 2>/dev/null || true
read -rsp 'appuser DB password (input hidden): ' DB_PASSWORD; echo
sudo docker run -d --name todo-backend-dev --restart unless-stopped -p 8081:8000 \
  -e DB_HOST=172.16.1.11 -e DB_PORT=3306 -e DB_USER=appuser -e DB_NAME=app \
  -e DB_PASSWORD="$DB_PASSWORD" -e SECRET_KEY="$(openssl rand -hex 32)" \
  todo-backend:pr6
unset DB_PASSWORD

sudo docker ps --filter name=todo-backend-dev
curl --fail --show-error --connect-timeout 5 http://127.0.0.1:8081/healthz
sudo docker exec todo-backend-dev python smoke.py
sudo docker logs --tail 20 todo-backend-dev
```

Expected: same as Part 7.

## Part 9 — worker-c: build and run temporary backend

```bash
cd ~
if [ ! -d Virtualisation_Projet ]; then
  git clone https://github.com/username24092005/Virtualisation_Projet.git
fi
cd Virtualisation_Projet
git fetch origin pull/6/head
git checkout FETCH_HEAD

cd app/backend
sudo docker build -t todo-backend:pr6 .

sudo docker rm -f todo-backend-dev 2>/dev/null || true
read -rsp 'appuser DB password (input hidden): ' DB_PASSWORD; echo
sudo docker run -d --name todo-backend-dev --restart unless-stopped -p 8081:8000 \
  -e DB_HOST=172.16.3.11 -e DB_PORT=3306 -e DB_USER=appuser -e DB_NAME=app \
  -e DB_PASSWORD="$DB_PASSWORD" -e SECRET_KEY="$(openssl rand -hex 32)" \
  todo-backend:pr6
unset DB_PASSWORD

sudo docker ps --filter name=todo-backend-dev
curl --fail --show-error --connect-timeout 5 http://127.0.0.1:8081/healthz
sudo docker exec todo-backend-dev python smoke.py
sudo docker logs --tail 20 todo-backend-dev
```

Expected: same as Part 7.

---

## Part 10 — gw-a: reach worker backend

```bash
whoami
ip -4 -br address
curl --fail --show-error --connect-timeout 5 http://172.16.2.12:8081/healthz
```

Expected: `ok`. Do not change firewall rules.

## Part 11 — gw-b: reach worker backend

```bash
whoami
ip -4 -br address
curl --fail --show-error --connect-timeout 5 http://172.16.1.12:8081/healthz
```

Expected: `ok`. Do not change firewall rules.

## Part 12 — gw-c: reach worker backend

```bash
whoami
ip -4 -br address
curl --fail --show-error --connect-timeout 5 http://172.16.3.12:8081/healthz
```

Expected: `ok`. Do not change firewall rules.

---

## Part 13 — Windows PowerShell: tunnel to Site A backend

Open a new Windows PowerShell window. Keep it open while using the browser.

```powershell
$Gateway = Read-Host 'Enter the reachable gw-a WAN or Tailscale IP'
$GatewayUser = Read-Host 'Enter the gw-a Ubuntu username'
$Check = Test-NetConnection $Gateway -Port 22
$Check
if ($Check.TcpTestSucceeded) {
    ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18083:172.16.2.12:8081 "$GatewayUser@$Gateway"
} else {
    Write-Host 'STOP: Windows cannot reach gateway SSH; report this result.'
}
```

Browser URL:

```text
http://127.0.0.1:18083/
```

## Part 14 — Windows PowerShell: tunnel to Site B backend

Open a separate Windows PowerShell window.

```powershell
$Gateway = Read-Host 'Enter the reachable gw-b WAN or Tailscale IP'
$GatewayUser = Read-Host 'Enter the gw-b Ubuntu username'
$Check = Test-NetConnection $Gateway -Port 22
$Check
if ($Check.TcpTestSucceeded) {
    ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18084:172.16.1.12:8081 "$GatewayUser@$Gateway"
} else {
    Write-Host 'STOP: Windows cannot reach gateway SSH; report this result.'
}
```

Browser URL:

```text
http://127.0.0.1:18084/
```

## Part 15 — Windows PowerShell: tunnel to Site C backend

Open a separate Windows PowerShell window.

```powershell
$Gateway = Read-Host 'Enter the reachable gw-c WAN or Tailscale IP'
$GatewayUser = Read-Host 'Enter the gw-c Ubuntu username'
$Check = Test-NetConnection $Gateway -Port 22
$Check
if ($Check.TcpTestSucceeded) {
    ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18085:172.16.3.12:8081 "$GatewayUser@$Gateway"
} else {
    Write-Host 'STOP: Windows cannot reach gateway SSH; report this result.'
}
```

Browser URL:

```text
http://127.0.0.1:18085/
```

## Part 16 — Windows PowerShell: optional tunnel health checks

Run only for tunnels currently open.

```powershell
curl.exe --fail --show-error --max-time 10 http://127.0.0.1:18083/healthz
curl.exe --fail --show-error --max-time 10 http://127.0.0.1:18084/healthz
curl.exe --fail --show-error --max-time 10 http://127.0.0.1:18085/healthz
```

Expected: `ok` for each open tunnel. Use HTTP, not HTTPS. Never paste passwords/keys.

---

## Part 17 — worker-a/b/c: optional cleanup after testing

Run on each worker only when you want to remove the temporary backend.

```bash
sudo docker rm -f todo-backend-dev
sudo docker image rm todo-backend:pr6
```

Expected: temporary container and image removed. This does not remove Galera, Garage,
Swarm, or the static preview.
