---
site: A
task_id: html-todo-interface
step: 1
status: completed
next_task: worker-a-preview-verify
artifact_path: SITE_A_HtmlTodoInterface.md
pushed: true
---

# Site A — HTML-only To-Do interface

> Historical Task 1 preparation handoff. Task 2 is now verified by user evidence:
> worker-a HTTP 200 and Windows browser access through an SSH tunnel. Read
> [SITE_A_WorkerPreviewVerified.md](SITE_A_WorkerPreviewVerified.md) for current
> state, connection troubleshooting, and the next task. Pending statements below
> describe what was known at Task 1 publication, not the current deployment status.

## Mental model & goal

Task 1 prepares the visible To-Do interface as one plain HTML file, with no CSS,
JavaScript, build tools, or backend. A temporary non-root Nginx container on worker-a
will serve it on LAN port 8080. This is a preview, not the final HA application:
it leaves ports 80/443 free for the future Traefik + Swarm deployment.

## Context & current state

- Repository: `username24092005/Virtualisation_Projet`.
- Session branch: `arena/91696b4e-virtualisation-projet`, based on
  `624be95d74e9ff150c0108978f1c2c4fc97a2ac7` (main at inspection time).
- Sources inspected: `README.md`, `Context_General.md`, `docs/ROADMAP.md`, and
  `SITE_C_GarageCluster.md`; `git fetch origin` retrieved remote references.
- This task explicitly targets **Site A**, overriding historical references to the
  operator being Site C. Older branch names in previous handoffs are historical only.
- worker-a: **172.16.2.12**, DNS **worker-a.cluster.lan**, Ubuntu Server, Docker
  Engine 29.x, already a worker in the existing six-node Swarm (per repository context).
- Manager-a: 172.16.2.11; infra-a/DNS: 172.16.2.10; gateway-a: 172.16.2.1.
- Repo records infrastructure increments 0–4 as done, Garage as prepared but deployment
  unverified, and the full application/Traefik stack as not started. No live VM status
  was inferred from those historical notes.
- Added `app/frontend/index.html` and dependency-free tests in `tests/test_frontend.py`.
- The interface has labeled example checkboxes, section navigation, a disabled new-task
  form, and explicit preview limitations. No task persistence, CRUD, login, API, SQL,
  file upload, or HA is implemented. Checkbox state is temporary browser state; do not
  rely on it surviving navigation or reload.
- Local checks: four Python tests pass, including a real local HTTP GET. Docker is not
  installed in the Arena sandbox; Nginx/container/VM deployment is **not tested here**.
  The sandbox has no lab LAN route. `completed` means the Task 1 code and command
  handoff are ready, **not** that worker-a deployment succeeded.

## Commands & workflow

Run the following blocks **in order**. Stop on any failed check and share the error.
Blocks 1–5 are required user actions, not commands already executed on the VM.

### 1. Connect to worker-a

From your PC, while connected to the existing lab LAN or Tailscale subnet routes:

```bash
# Replace YOUR_VM_USER with your existing Ubuntu username; no new account is needed.
ssh YOUR_VM_USER@172.16.2.12
```

All commands through block 5 now run **inside worker-a**:

```bash
hostname
ip -4 -br address
sudo docker version
sudo docker info --format '{{.Swarm.LocalNodeState}}'
command -v git
command -v curl
command -v python3
```

Expected: LAN IP `172.16.2.12`, Docker server available, Swarm state `active`.
If the IP is different, stop: you may be on the wrong VM. Do **not** run `swarm init`,
leave/rejoin Swarm, change Galera/Garage, or open the Docker API.
If tools are missing, install only the missing tools using the VM's normal Ubuntu
package repositories, for example:

```bash
sudo apt-get update
sudo apt-get install -y git curl python3
```

### 2. Retrieve this task's files

First installation only (the destination must not already exist):

```bash
git clone --branch arena/91696b4e-virtualisation-projet --single-branch \
  https://github.com/username24092005/Virtualisation_Projet.git "$HOME/todo-site-a"
cd "$HOME/todo-site-a"
git branch --show-current
git log -1 --oneline
python3 -m unittest discover -s tests -v
cat app/frontend/index.html
```

If that directory already contains this checkout, use this block **instead** of cloning:

```bash
cd "$HOME/todo-site-a"
git status --short
git branch --show-current
# Stop if there are local changes or the branch differs from the branch above.
git pull --ff-only origin arena/91696b4e-virtualisation-projet
python3 -m unittest discover -s tests -v
```

Expected: the session branch and four passing tests. Do not put credentials in clone URLs.

### 3. Check the preview name and port are unused

```bash
cd "$HOME/todo-site-a"
sudo docker ps -a --filter name=todo-html-a
sudo ss -ltnp 'sport = :8080'
sudo docker ps --format 'table {{.Names}}\t{{.Ports}}'
```

There must be no existing container named `todo-html-a` and no listener or existing
Docker publication using port 8080. If either is occupied, stop and inspect rather than
removing another service. The final `docker run` will also fail if Docker finds a bind
conflict.

### 4. Start the temporary web server

This uses a plain container **on worker-a only**, not a Swarm service. Therefore it
is neither rescheduled nor highly available. The image must be downloadable from
worker-a; the image pull has not been verified from the Arena sandbox.

```bash
cd "$HOME/todo-site-a"
sudo docker pull nginxinc/nginx-unprivileged:stable-alpine
sudo docker run -d \
  --name todo-html-a \
  --restart unless-stopped \
  --user 101:101 \
  --read-only \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --tmpfs /tmp:rw,noexec,nosuid,size=32m,mode=1777 \
  --publish 172.16.2.12:8080:8080 \
  --mount "type=bind,src=$PWD/app/frontend/index.html,dst=/usr/share/nginx/html/index.html,readonly" \
  --entrypoint nginx \
  nginxinc/nginx-unprivileged:stable-alpine -g 'daemon off;'
```

The image's Nginx listens on container port 8080 and uses `/tmp` for writable runtime
files. Overriding its entrypoint avoids startup scripts editing read-only configuration.
The HTML mount is read-only. `stable-alpine` is a moving tag chosen for this temporary
preview; record the resolved digest below and pin the verified digest for a later
reproducible Swarm deployment.

```bash
sudo docker image inspect nginxinc/nginx-unprivileged:stable-alpine \
  --format '{{json .RepoDigests}}'
```

### 5. Verify on the VM, then from your PC

On worker-a:

```bash
sudo docker ps --filter name=todo-html-a
sudo docker logs --tail 30 todo-html-a
sudo docker exec todo-html-a nginx -t
sudo docker inspect todo-html-a \
  --format 'user={{.Config.User}} readonly={{.HostConfig.ReadonlyRootfs}} ports={{json .NetworkSettings.Ports}}'
curl --fail --show-error -I http://172.16.2.12:8080/
curl --fail --show-error http://172.16.2.12:8080/ | grep -F '<h1>To-Do List</h1>'
```

Expected: container `Up`, Nginx config successful, `user=101:101 readonly=true`,
HTTP `200 OK`, and the heading. If startup is still in progress, inspect the logs
and retry the curl after the container is running.

From your PC (not inside Arena), open:

```text
http://172.16.2.12:8080/
```

Optional, if your PC resolves the lab DNS:

```text
http://worker-a.cluster.lan:8080/
```

Expected in the browser: default browser appearance, three example checkboxes,
section links, and a disabled Add task form. Checkboxes are clickable; new tasks
cannot be added or saved. No database or S3 credentials belong in this HTML.

**If the VM curl works but the PC cannot reach port 8080:** the repo only describes
80/443 as app firewall ports; temporary 8080 may be blocked between networks. Do not
flush firewall rules or expose it broadly to WAN. Use an SSH tunnel from your PC:

```bash
ssh -N -L 18080:172.16.2.12:8080 YOUR_VM_USER@172.16.2.12
```

Keep that terminal open, then browse `http://localhost:18080/` **on your PC**. This
localhost URL is deliberately the PC end of the tunnel, not an Arena/backend URL.
Alternatively, have the network owner add a narrowly scoped temporary firewall rule
after inspecting the current nftables policy. Docker-published ports can bypass UFW;
do not assume UFW alone restricts exposure.

### Stop or remove only this preview (optional rollback)

```bash
# On worker-a; stop it without deleting the HTML or touching the Swarm.
sudo docker stop todo-html-a
# Resume later:
sudo docker start todo-html-a
# OR remove the stopped preview container when replacing it:
# sudo docker rm todo-html-a
```

### Repository workflow executed by the coding agent

Inspection and checks (in the Arena repository, not on worker-a):

```bash
git status --short
git branch --show-current
git remote -v
git fetch origin
git log -5 --oneline
cat README.md
cat Context_General.md
cat docs/ROADMAP.md
cat SITE_C_GarageCluster.md
git rev-parse HEAD
git rev-parse origin/main
python3 -m unittest discover -s tests -v
git diff --check
```

Publish Task 1 to the **current session branch only**:

```bash
git add app/frontend/index.html tests/test_frontend.py SITE_A_HtmlTodoInterface.md README.md
git commit -m "Add Site A HTML-only To-Do preview and worker deployment handoff"
git push origin arena/91696b4e-virtualisation-projet
# Verify the two hashes match and the working tree is clean:
git rev-parse HEAD
git ls-remote --heads origin arena/91696b4e-virtualisation-projet
git status --short
```

## Code & artifacts

| Path | Contract |
|---|---|
| `app/frontend/index.html` | Complete UTF-8 HTML5 page; no CSS, scripts, external resources, or API calls |
| `tests/test_frontend.py` | Standard-library tests for HTML-only constraints, labels/navigation, preview wording, and HTTP serving |
| `SITE_A_HtmlTodoInterface.md` | This self-contained Task 1 handoff and VM deployment procedure |

To inspect the exact page source, without duplicating it in this document:

```bash
cat app/frontend/index.html
```

The future backend must not assume example checkbox IDs are Galera IDs. Existing DB
`notes_app` currently has `users` and `notes`, not a finalized tasks schema. Do not
invent SQL fields, expose database/S3 services to browsers, or hardcode secrets in HTML.

## What is next

**Next task: `worker-a-preview-verify` — execute and verify this preview, then report back.**

Immediate starting actions:

1. SSH into worker-a and confirm the IP and Docker state (block 1).
2. Fetch the branch and run the four tests (block 2).
3. Check port/name conflicts, run the container, and verify HTTP/browser output
   (blocks 3–5).
4. Send back `docker ps`, the HTTP status, the image digest, and any startup error.
   Do not send passwords, keys, tokens, or full unrelated container inspection output.

Acceptance criteria:

- [ ] worker-a serves this HTML page with HTTP 200 on LAN port 8080.
- [ ] PC browser reaches it directly or through the documented SSH tunnel.
- [ ] Page has no CSS or JavaScript and clearly labels unsaved demo state.
- [ ] Container is non-root with a read-only root filesystem.
- [ ] Existing Swarm, Galera, Garage, DNS, and firewall configuration remain intact.

Only after the user confirms this result should a separate task define real task
creation/storage (backend API and schema), then replace this preview with a tested
Swarm/Traefik stack. Those are not completed by Task 1; Garage verification and existing
security loose ends remain as recorded in the project roadmap.
