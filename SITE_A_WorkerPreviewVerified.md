---
site: A
task_id: worker-a-preview-verify
step: 2
status: completed
next_task: backend-contract-and-prerequisites
artifact_path: SITE_A_WorkerPreviewVerified.md
pushed: true
---

# Site A — worker preview verified and Windows access restored

## Mental model & goal

The HTML page and Windows access are separate layers. Task 2 verifies the deployed
Site A preview and records how an SSH tunnel made it accessible from Windows.
The next task is backend planning and prerequisite verification, not another HTML
deployment and not an assertion that the full HA stack is finished.

## Context & current state

Updated 2026-12-04 from the user's VM outputs and browser confirmation.

### Verified by user evidence

- worker-a `enp0s3`: `172.16.2.12/24`; default route via `172.16.2.1`.
- Container `todo-html-a`, image `nginxinc/nginx-unprivileged:stable-alpine`, was Up;
  publication `172.16.2.12:8080 -> container 8080/tcp`.
- HTTP HEAD on worker-a returned `200 OK`, `Content-Type: text/html`, length 2287;
  GET contained `<h1>To-Do List</h1>`. Nginx reported version 1.30.6.
- worker-a SSH service is active and listening on `0.0.0.0:22` and `[::]:22`.
- Actual VM account used in supplied worker/gateway prompts: `vboxuser`.
- Windows direct SSH attempts to `172.16.2.12:22` timed out.
- gw-a addresses observed: WAN `10.79.86.202/24` on enp0s3, LAN
  `172.16.2.1/24` on enp0s8, Tailscale `100.96.43.69/32`.
  These are observations, not permanent assignments; recheck before reuse.
- User confirmed the website now displays in the Windows browser at
  `http://127.0.0.1:18080/` after gateway tunnel instructions.

### Diagnosis and correction

The web server was healthy. Windows could not establish a direct SSH connection
to the worker LAN address, so a direct-to-worker tunnel could not start either.
A timeout is a reachability symptom, not proof of a particular missing route or
firewall rule. No Windows routing table, firewall trace, or packet capture was
provided; the exact routing/filtering cause remains undetermined.

The working access method is an SSH local forward: the Windows browser connects
to Windows loopback port 18080; SSH carries that traffic through the reachable
gateway connection; the remote SSH endpoint connects to worker-a port 8080.
The advice offered both gw-a WAN and Tailscale endpoints. **The user has not stated
which gateway endpoint was used**, so preserve the actually working command rather
than assuming either one was verified.

```text
Windows browser http://127.0.0.1:18080/
  -> local SSH listener on Windows port 18080
  -> SSH connection to a reachable gw-a address
  -> worker-a 172.16.2.12:8080
  -> Nginx serves app/frontend/index.html
```

Using `worker-a` or `worker-b` as the SSH username was also incorrect; the account
shown in the VM prompts is `vboxuser`. However, incorrect usernames did not explain
the timeout: that happened before SSH authentication.

No network/firewall modification was requested as the fix. No evidence was supplied
of such changes; this handoff does not certify their live state. Tunneling works
around direct access; it does **not** prove direct LAN access is repaired.

### Still unverified / out of scope

- Which gw-a SSH address was used successfully and its image digest.
- Runtime non-root/read-only settings (the deployment command requested them, but
  no inspect output was supplied yet).
- Current health of all Swarm, Galera and Garage nodes.
- Public/shared DNS, HTTPS, persistence, CRUD, uploads, multi-worker deployment,
  automatic failover, and full security/HA acceptance tests.
- The page remains HTML-only. Its form is disabled and checkbox state is not saved.

## Commands & workflow

### 1. Evidence already executed by the user

On worker-a:

```bash
curl --fail --show-error -I http://172.16.2.12:8080/
curl --fail --show-error http://172.16.2.12:8080/ | grep -F '<h1>To-Do List</h1>'
sudo docker ps -a --filter name=todo-html-a
curl -I --connect-timeout 5 http://172.16.2.12:8080/
sudo docker logs --tail 50 todo-html-a
ip -4 -br address
ip route
sudo systemctl is-active ssh
sudo ss -ltnp 'sport = :22'
```

On gw-a:

```bash
ip -4 -br address
ip route
sudo tailscale status
```

These checks were run on the user's VMs, not by the Arena sandbox.

### 2. Reopen browser access when needed

Use the gateway endpoint that actually worked. First check gateway-to-worker HTTP
from the gw-a console if troubleshooting:

```bash
curl -I --connect-timeout 5 http://172.16.2.12:8080/
```

Then choose **one** of the following from **Windows PowerShell**, not from a VM.
WAN option, if Windows can reach this observed WAN address:

```powershell
Test-NetConnection 10.79.86.202 -Port 22
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18080:172.16.2.12:8080 vboxuser@10.79.86.202
```

Or Tailscale option, if Windows is connected and permitted to reach gw-a:

```powershell
Test-NetConnection 100.96.43.69 -Port 22
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18080:172.16.2.12:8080 vboxuser@100.96.43.69
```

Only start SSH after the selected port test succeeds. Keep that PowerShell window
open, and open `http://127.0.0.1:18080/` in the Windows browser. Closing SSH stops
browser access via the tunnel; it does not stop Nginx on worker-a. If the local port
is occupied, stop your previous tunnel or choose a different local port consistently.
Each friend needs their own authorized route/SSH access and their own tunnel;
`127.0.0.1` always refers to the computer running the browser, not the whole team.

### 3. Recommended final Site A evidence (not a blocker for teammates planning)

On worker-a, collect only these non-secret fields:

```bash
sudo docker inspect todo-html-a \
  --format 'user={{.Config.User}} readonly={{.HostConfig.ReadonlyRootfs}}'
sudo docker image inspect nginxinc/nginx-unprivileged:stable-alpine \
  --format '{{json .RepoDigests}}'
```

Expected security settings: `user=101:101 readonly=true`. Record the digest and the
successful gateway endpoint in the next handoff; do not post passwords, keys,
full unrelated inspect output, or Tailscale account listings.

### 4. Teammates: retrieve the latest handoff

These files are on the Site A session branch, **not necessarily main**. For a new
read-only review checkout, use a new destination directory:

```bash
git clone --branch arena/91696b4e-virtualisation-projet --single-branch \
  https://github.com/username24092005/Virtualisation_Projet.git site-a-review
cd site-a-review
cat SITE_A_WorkerPreviewVerified.md
cat Context_General.md
cat docs/ROADMAP.md
python3 -m unittest discover -s tests -v
```

An agent in another Arena session must respect its own current branch. It should
read this branch's handoff without switching that session's working branch.
Coordinate integration through a reviewed PR rather than overwriting teammates'
branches or assuming these changes are already on main.

### 5. Repository workflow executed by the agent for Task 2

```bash
git status --short
git branch --show-current
# Edited the handoffs, README, context, and roadmap; then checked:
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
git diff --check
git add SITE_A_WorkerPreviewVerified.md SITE_A_HtmlTodoInterface.md README.md Context_General.md docs/ROADMAP.md
git commit -m "Record verified Site A preview and Windows tunnel handoff"
git push origin arena/91696b4e-virtualisation-projet
git rev-parse HEAD
git ls-remote --heads origin arena/91696b4e-virtualisation-projet
git status --short
```

## Code & artifacts

- `app/frontend/index.html`: existing static HTML page, unchanged in Task 2.
- `tests/test_frontend.py`: four dependency-free tests, unchanged in Task 2.
- `SITE_A_HtmlTodoInterface.md`: original deployment recipe and Task 1 history.
- `SITE_A_WorkerPreviewVerified.md`: current Site A handoff; supersedes pending
  deployment/browser-verification statements in the original handoff.
- `docs/runbooks/05-garage.md`, `SITE_C_GarageCluster.md`: Garage prerequisites;
  deployment success still requires separate evidence.

Future backend contracts must be agreed before implementation: language/framework,
server-rendered HTML versus JS (current requirement is **no CSS/JS**), task schema,
API/form behavior, user identity/auth scope, DB credentials delivered privately,
and whether uploads belong in the initial backend task. Server-rendered HTML forms
can support real CRUD without adding JavaScript; no framework was selected here.
Existing database `notes_app` has `users` and `notes`; do not assume a `tasks` table
or hardcoded Galera auto-increment values.

## What is next

**Next task: `backend-contract-and-prerequisites`.** Teammates can start planning now;
there is no mandatory additional frontend installation on Site A.

Immediate actions, in order:

1. Read this handoff, the overall context, and the roadmap. Keep the current preview
   running as a known-good baseline; no second Swarm and no cluster reinitialization.
2. Confirm the backend scope with the team. Recommended discussion: keep HTML-only
   presentation and implement server-rendered add/list/complete/delete operations.
   This is a proposal, not an implemented or user-approved schema/stack.
3. With the infra owners, verify the limited Galera `appuser` account, schema, and
   healthy 3-node cluster before DB integration. Use existing runbooks and handle
   credentials privately, not in chat or Git.
4. Have Site C report Garage deployment/cross-site object-test results. Upload
   integration and whole-stack acceptance wait for that evidence; backend planning
   and DB-only work need not wait on object storage.
5. Prepare the next site's own `SITE_<X>_<PascalCaseSummary>.md` with confirmed scope,
   prerequisites, exact commands, code/contracts, checks, and remaining blockers.
6. Later, package and deploy through Swarm + Traefik with HTTPS, secrets, and
   multi-worker failover. The SSH tunnel is a developer preview, not final ingress.

Acceptance criteria for the next task:

- [ ] Backend language, ownership, HTML-only/no-JS constraint, and CRUD/auth scope agreed.
- [ ] Actual existing DB schema and least-privilege access verified before migrations.
- [ ] Garage status recorded accurately; uploads blocked until storage tests pass.
- [ ] No secret committed and no destructive cluster/network changes made.
- [ ] Exact next implementation task and site owner recorded in a new handoff.

Suggested message for a teammate's next conversation:

```text
Read SITE_A_WorkerPreviewVerified.md from branch
arena/91696b4e-virtualisation-projet in username24092005/Virtualisation_Projet,
then Context_General.md and docs/ROADMAP.md. Site A's HTML-only preview is deployed
on worker-a:8080 and visible from Windows through an SSH tunnel on local port 18080.
Next task is backend-contract-and-prerequisites. I own site [A/B/C]. Confirm backend
scope and DB/storage prerequisites before implementing anything. Keep no CSS/JS
unless we explicitly change that requirement. Do not recreate the Swarm or bootstrap
Galera. Respect this conversation's current branch and write a site handoff.
```
