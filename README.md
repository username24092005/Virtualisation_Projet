# Virtualisation_Projet

3-site high-availability infrastructure (sites A, B, C — 4 VMs each: gw, infra, manager, worker).
Docker Swarm + MariaDB Galera + Garage (S3) + BIND9 DNS + Traefik, with HA failure testing.

- **Full project context (start here):** [Context_General.md](Context_General.md)
- **⭐ Absolute start / run / shut-down guide (all sites, all components):** [docs/runbooks/00-absolute-guide.md](docs/runbooks/00-absolute-guide.md)
- **Roadmap & current state:** [docs/ROADMAP.md](docs/ROADMAP.md)
- **Next step (increment 6 — deploy shared Swarm/Traefik app):** [SITE_C_SwarmTraefikContract.md](SITE_C_SwarmTraefikContract.md)
- **Garage runbook:** [docs/runbooks/05-garage.md](docs/runbooks/05-garage.md)
- **Active handoff (site C):** [SITE_C_SwarmTraefikContract.md](SITE_C_SwarmTraefikContract.md)
- **Swarm/Traefik commands-only:** [docs/runbooks/07-swarm-traefik-commands.md](docs/runbooks/07-swarm-traefik-commands.md)
- **Swarm/Traefik per-site commands-only:** [docs/runbooks/07-swarm-traefik-per-site-commands.md](docs/runbooks/07-swarm-traefik-per-site-commands.md)
- **Swarm stack:** [infra/backend/stack.yaml](infra/backend/stack.yaml)
- **Backend source:** [app/backend/](app/backend/) — Flask/Gunicorn/PyMySQL, HTML-only, DB-only tasks CRUD
- **Backend commands-only (all sites):** [docs/runbooks/06-backend-commands.md](docs/runbooks/06-backend-commands.md)
- Config templates: [infra/garage/](infra/garage/)

## Commands-first version 2 — Sites A, B, C

- **[All per-site worker, gateway, and Windows commands](SITE_A_MultiSiteHtmlPreview.md)**
- Site A: verify the existing preview. Sites B/C: first deployment using
  `bash infra/frontend/deploy-preview.sh b` or `c` on the matching worker.
- This is the static HTML preview only, not the backend or a completed HA deployment.
- User reports previews functional on A/B/C; collect the evidence checklist in
  [SITE_C_SitePreviewAndGarageReported.md](SITE_C_SitePreviewAndGarageReported.md).

## Site A — HTML-only website preview

- **Current Site A handoff (verified preview + team next steps):** [SITE_A_WorkerPreviewVerified.md](SITE_A_WorkerPreviewVerified.md)
- **Task 1 handoff and worker-a commands:** [SITE_A_HtmlTodoInterface.md](SITE_A_HtmlTodoInterface.md)
- **Page source:** [app/frontend/index.html](app/frontend/index.html)
- Plain HTML only: no CSS/JavaScript, backend, or persistence. User verified HTTP 200
  on worker-a (`172.16.2.12:8080`) and Windows browser access through an SSH tunnel
  at `http://127.0.0.1:18080/`; this is not the HA stack.
- Next application task: live prerequisite check and temporary worker backend test;
  see [SITE_C_BackendTasksCrud.md](SITE_C_BackendTasksCrud.md). Site A preview updates
  are already integrated into main.
- Local checks: `python3 -m unittest discover -s tests -v`. Frontend/preview tests are
  standard-library only; backend route tests require Flask (`pip install -r app/backend/requirements.txt`).

Secrets never go into this repo (security audit S3) — see `.gitignore`.
