---
site: A
task_id: multi-site-html-preview-commands
step: 3
status: completed
next_task: multi-site-preview-results-and-backend-contract
artifact_path: SITE_A_MultiSiteHtmlPreview.md
pushed: true
---

# Version 2 — commands for the HTML preview at Sites A, B, and C

## Mental model & goal

Deploy the same **HTML-only preview** to each existing worker and access each preview
from Windows through its site's gateway. Site A is already running: verify it, do
not reinstall it. Sites B/C can optionally run independent copies for review.
This does not build a backend, connect a database, or implement HA.

## Context & current state

- Site A's worker HTTP 200 and Windows browser access on local port 18080 were
  confirmed by the user. See `SITE_A_WorkerPreviewVerified.md` for evidence.
- Sites B/C deployments are **not yet verified**. Their hostnames may simply be
  `worker` instead of `worker-b`/`worker-c`; use the local LAN address to identify them.
- Existing Ubuntu workers have Docker and belong to one shared Swarm. No Swarm
  initialization, cluster joining, database bootstrap, or firewall replacement is needed.
- Version 2 adds `infra/frontend/deploy-preview.sh a|b|c` to select the correct
  LAN IP and generate site-specific HTML labels. It uses the same static page,
  a non-root Nginx container, read-only mounts/root filesystem, and a temporary
  LAN-only publication on port 8080. It refuses to replace an existing container,
  run on a manager, or proceed without the expected worker IP/active Swarm state.
- The moving image tag is suitable for a temporary preview; collect its digest
  and pin a verified digest for any later reproducible production deployment.
- No new runtime resources are created on managers or infra VMs. Gateway commands
  are read-only checks. Existing Site A HTML/container configuration is not changed.
- `status: completed` means this commands package is prepared and pushed. It does
  not mean Sites B/C have executed it or passed acceptance checks.

| Site | Worker LAN IP | Gateway LAN IP | Preview container | Suggested Windows local port |
|---|---|---|---|---|
| A | 172.16.2.12 | 172.16.2.1 | todo-html-a | 18080 |
| B | 172.16.1.12 | 172.16.1.1 | todo-html-b | 18081 |
| C | 172.16.3.12 | 172.16.3.1 | todo-html-c | 18082 |

**Scope warning:** these are all commands for the current static website preview,
not all commands to finish the entire infrastructure project. Garage has a separate
runbook; backend, HTTPS, Swarm deployment, monitoring, backups and HA tests still
need scoped implementation work. Three independent Nginx previews are not one HA app.

## Commands & workflow

Run one site's worker block, then its gateway block, then its Windows block.
Each friend runs commands only on their own VMs. Stop on an error and share it
without secrets. Do not paste Windows PowerShell commands into Ubuntu or vice versa.

### 0. Tool prerequisites — only if missing (each worker)

From the VirtualBox worker console or an existing authorized SSH connection:

```bash
command -v git
command -v python3
command -v curl
command -v bash
command -v ip
sudo docker version
```

If Git/Python/curl are missing, on that Ubuntu worker:

```bash
sudo apt-get update
sudo apt-get install -y git python3 curl
```

If Docker is missing/unavailable or the node is not already a Swarm worker, stop
and coordinate with the infrastructure owner; this preview is not a Docker/Swarm
installation guide. New clone destinations below must not already exist. Do not
force-clean or overwrite a teammate's checkout.

### 1A. Site A — worker-a: verify the existing website

Run on **worker-a** (the user already deployed this site):

```bash
hostname
ip -4 -br address
sudo docker ps -a --filter name=todo-html-a
curl --fail --show-error --connect-timeout 5 -I http://172.16.2.12:8080/
curl --fail --show-error http://172.16.2.12:8080/ | grep -F '<h1>To-Do List</h1>'
sudo docker inspect todo-html-a \
  --format 'user={{.Config.User}} readonly={{.HostConfig.ReadonlyRootfs}}'
sudo docker image inspect nginxinc/nginx-unprivileged:stable-alpine \
  --format '{{json .RepoDigests}}'
```

Expected: `Up`, HTTP 200, heading, and `user=101:101 readonly=true`.
Do not run the installer over the existing container.

**Only for a fresh Site A worker with no `todo-html-a` container**, use this block
instead. This is optional, not part of upgrading an already-working Site A:

```bash
sudo ss -ltnp 'sport = :8080'
sudo docker ps --format 'table {{.Names}}\t{{.Ports}}'
# Stop if another service/container already uses port 8080.
git clone --branch arena/91696b4e-virtualisation-projet --single-branch \
  https://github.com/username24092005/Virtualisation_Projet.git "$HOME/todo-preview-v2-a"
cd "$HOME/todo-preview-v2-a"
python3 -m unittest discover -s tests -v
bash infra/frontend/deploy-preview.sh a
```

### 1B. Site B — worker-b: deploy the preview

Run on **worker-b**, not manager-b or infra-b:

```bash
hostname
ip -4 -br address
sudo docker info --format 'swarm={{.Swarm.LocalNodeState}} manager={{.Swarm.ControlAvailable}}'
sudo docker ps -a --filter name=todo-html-b
sudo ss -ltnp 'sport = :8080'
sudo docker ps --format 'table {{.Names}}\t{{.Ports}}'
```

Expected IP `172.16.1.12`, `swarm=active manager=false`. If `todo-html-b` already
exists, verify it using the checks below instead of installing again. Stop if port
8080 belongs to another service.

```bash
git clone --branch arena/91696b4e-virtualisation-projet --single-branch \
  https://github.com/username24092005/Virtualisation_Projet.git "$HOME/todo-preview-v2-b"
cd "$HOME/todo-preview-v2-b"
python3 -m unittest discover -s tests -v
bash infra/frontend/deploy-preview.sh b
```

Verify on **worker-b**:

```bash
sudo docker ps --filter name=todo-html-b
sudo docker logs --tail 20 todo-html-b
curl --fail --show-error --connect-timeout 5 -I http://172.16.1.12:8080/
curl --fail --show-error http://172.16.1.12:8080/ | grep -F 'Site B - worker-b'
sudo docker inspect todo-html-b \
  --format 'user={{.Config.User}} readonly={{.HostConfig.ReadonlyRootfs}}'
```

### 1C. Site C — worker-c: deploy the preview

Run on **worker-c**, not manager-c or infra-c:

```bash
hostname
ip -4 -br address
sudo docker info --format 'swarm={{.Swarm.LocalNodeState}} manager={{.Swarm.ControlAvailable}}'
sudo docker ps -a --filter name=todo-html-c
sudo ss -ltnp 'sport = :8080'
sudo docker ps --format 'table {{.Names}}\t{{.Ports}}'
```

Expected IP `172.16.3.12`, `swarm=active manager=false`. If `todo-html-c` already
exists, verify it instead. Stop if port 8080 belongs to another service.

```bash
git clone --branch arena/91696b4e-virtualisation-projet --single-branch \
  https://github.com/username24092005/Virtualisation_Projet.git "$HOME/todo-preview-v2-c"
cd "$HOME/todo-preview-v2-c"
python3 -m unittest discover -s tests -v
bash infra/frontend/deploy-preview.sh c
```

Verify on **worker-c**:

```bash
sudo docker ps --filter name=todo-html-c
sudo docker logs --tail 20 todo-html-c
curl --fail --show-error --connect-timeout 5 -I http://172.16.3.12:8080/
curl --fail --show-error http://172.16.3.12:8080/ | grep -F 'Site C - worker-c'
sudo docker inspect todo-html-c \
  --format 'user={{.Config.User}} readonly={{.HostConfig.ReadonlyRootfs}}'
```

### 2A. Site A — gateway-a checks

Run on **gw-a**:

```bash
whoami
ip -4 -br address
sudo tailscale ip -4
curl --fail --show-error --connect-timeout 5 -I http://172.16.2.12:8080/
```

### 2B. Site B — gateway-b checks

Run on **gw-b**:

```bash
whoami
ip -4 -br address
sudo tailscale ip -4
curl --fail --show-error --connect-timeout 5 -I http://172.16.1.12:8080/
```

### 2C. Site C — gateway-c checks

Run on **gw-c**:

```bash
whoami
ip -4 -br address
sudo tailscale ip -4
curl --fail --show-error --connect-timeout 5 -I http://172.16.3.12:8080/
```

For each site, record the gateway username and an address **reachable from Windows**:
its WAN address on the same accessible network, or its Tailscale address if Windows
is connected and authorized. A gateway's LAN address is not automatically reachable
from Windows. Do not assume historical WAN/Tailscale addresses are still correct.
If gateway curl fails or curl is missing, stop and report it; do not flush firewall rules.

### 3A. Windows PowerShell — view Site A

If the previous Site A tunnel still works, keep using it and skip this block.
Otherwise open a **new Windows PowerShell window**:

```powershell
$Gateway = Read-Host 'Enter the reachable gw-a WAN or Tailscale IP'
$GatewayUser = Read-Host 'Enter the gw-a Ubuntu username (Site A used vboxuser)'
$Check = Test-NetConnection $Gateway -Port 22
$Check
if ($Check.TcpTestSucceeded) {
    ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18080:172.16.2.12:8080 "$GatewayUser@$Gateway"
} else {
    Write-Host 'STOP: Windows cannot reach gateway SSH; report this result.'
}
```

Keep that window open. Windows browser URL:

```text
http://127.0.0.1:18080/
```

### 3B. Windows PowerShell — view Site B

Open a separate **Windows PowerShell window**:

```powershell
$Gateway = Read-Host 'Enter the reachable gw-b WAN or Tailscale IP'
$GatewayUser = Read-Host 'Enter the gw-b Ubuntu username printed by whoami'
$Check = Test-NetConnection $Gateway -Port 22
$Check
if ($Check.TcpTestSucceeded) {
    ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18081:172.16.1.12:8080 "$GatewayUser@$Gateway"
} else {
    Write-Host 'STOP: Windows cannot reach gateway SSH; report this result.'
}
```

Keep that window open. Windows browser URL:

```text
http://127.0.0.1:18081/
```

### 3C. Windows PowerShell — view Site C

Open a separate **Windows PowerShell window**:

```powershell
$Gateway = Read-Host 'Enter the reachable gw-c WAN or Tailscale IP'
$GatewayUser = Read-Host 'Enter the gw-c Ubuntu username printed by whoami'
$Check = Test-NetConnection $Gateway -Port 22
$Check
if ($Check.TcpTestSucceeded) {
    ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18082:172.16.3.12:8080 "$GatewayUser@$Gateway"
} else {
    Write-Host 'STOP: Windows cannot reach gateway SSH; report this result.'
}
```

Keep that window open. Windows browser URL:

```text
http://127.0.0.1:18082/
```

Use HTTP, not HTTPS. The SSH client may request gateway authentication; never paste
passwords or keys into chat/Git. Verify a first-time SSH host key through a trusted
channel. If a local port is already in use, reuse the existing working tunnel or
choose another local port and use it consistently in the browser.

### 4. Optional browser-path checks (a second Windows PowerShell window)

Run only the checks for tunnels you currently have open:

```powershell
curl.exe --fail --show-error --max-time 10 -I http://127.0.0.1:18080/
curl.exe --fail --show-error --max-time 10 -I http://127.0.0.1:18081/
curl.exe --fail --show-error --max-time 10 -I http://127.0.0.1:18082/
```

Expected for each running preview: HTTP 200 and the correct site label in the browser.
Checkboxes are a demo; the Add task form stays disabled. Each friend's localhost
address is private to their own PC and only works with their own authorized tunnel.

### 5. Diagnostics / optional stop commands (not normal deployment steps)

On the corresponding worker, inspect before changing anything:

```bash
# Site A only:
sudo docker logs --tail 50 todo-html-a
# Site B only:
sudo docker logs --tail 50 todo-html-b
# Site C only:
sudo docker logs --tail 50 todo-html-c
```

To stop only your own preview, run the matching command on that worker:

```bash
# Optional: worker-a only
sudo docker stop todo-html-a
# Optional: worker-b only
sudo docker stop todo-html-b
# Optional: worker-c only
sudo docker stop todo-html-c
```

Resume with `docker start` using the same container name and `sudo`. Do not delete
containers or data to resolve an error without first checking ownership. The script
never removes an existing container, including a failed one. If a run fails, report
its logs/error; a failed run is not proof of a working deployment. No `swarm init`,
`swarm leave`, `nft flush ruleset`, or Galera bootstrap belongs in this workflow.

### 6. Git workflow executed by the coding agent

In the Arena repository, not on the VMs:

```bash
git status --short
git branch --show-current
bash -n infra/frontend/deploy-preview.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
git diff --check
git add SITE_A_MultiSiteHtmlPreview.md infra/frontend/deploy-preview.sh tests/test_preview_deploy.py README.md docs/ROADMAP.md
git commit -m "Add commands-first HTML preview deployment for all three sites"
git push origin arena/91696b4e-virtualisation-projet
git rev-parse HEAD
git ls-remote --heads origin arena/91696b4e-virtualisation-projet
git status --short
```

## Code & artifacts

| Path | Purpose |
|---|---|
| `SITE_A_MultiSiteHtmlPreview.md` | Version 2 commands package, coordinated from Site A |
| `infra/frontend/deploy-preview.sh` | Opt-in first deployment to an existing worker, argument a/b/c |
| `app/frontend/index.html` | Unchanged canonical HTML source; installer substitutes site/worker labels |
| `tests/test_preview_deploy.py` | Offline Bash syntax, invalid argument, and site-label rendering tests |
| `tests/test_frontend.py` | Existing HTML and local HTTP tests |

Generated runtime files are outside the checkout, at `~/todo-html-preview-<site>/html/`.
No secrets are generated or required by this preview. Only the installer-created
container is new; the script uses plain Docker, not Swarm services. Non-root Nginx
still requires Docker administration through `sudo` on the host. Port binding to a
LAN address is not an access-control policy: Docker publications may bypass UFW;
keep the gateway firewall intact and do not expose 8080 to the public WAN.

Seven offline tests pass, but Docker/Nginx startup and Windows commands were not run
by the agent (no Docker/lab route/Windows shell in this sandbox). Site A's earlier
user evidence still applies; no Sites B/C success is claimed.

## What is next

**Next task: `multi-site-preview-results-and-backend-contract`.**

1. Site A keeps the known-good preview; Sites B/C may execute their blocks and send
   HTTP status, browser confirmation, site label, and non-root/read-only output.
2. For each new deployment, acceptance is HTTP 200 on the worker and gateway,
   Windows browser access through a verified SSH gateway, the correct site label,
   and `user=101:101 readonly=true`, with no disturbance to existing services.
3. Site B/C previews are optional review tools, **not prerequisites** for backend
   planning. All three sites running static Nginx does not establish HA.
4. Agree backend language/framework, server-rendered HTML forms (to preserve no JS),
   CRUD/auth behavior, and actual DB schema. Verify limited `appuser`/Galera health
   before SQL integration. Verify Garage separately before uploads.
5. Then implement and test the backend as a separate task, followed by a shared
   Swarm/Traefik deployment. Do not represent this commands package as that work.
6. Each teammate records executed results and the next owner in their own
   `SITE_B_*.md` or `SITE_C_*.md` handoff. In another Arena session, use that session's
   current branch; read this handoff without switching/overwriting its tracked branch.

Changes here are pushed to `arena/91696b4e-virtualisation-projet`, not automatically
merged into main. Share this branch/file link until a reviewed integration occurs.
