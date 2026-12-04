# Virtualisation_Projet

3-site high-availability infrastructure (sites A, B, C — 4 VMs each: gw, infra, manager, worker).
Docker Swarm + MariaDB Galera + Garage (S3) + BIND9 DNS + Traefik, with HA failure testing.

- **Full project context (start here):** [Context_General.md](Context_General.md)
- **Roadmap & current state:** [docs/ROADMAP.md](docs/ROADMAP.md)
- **Next step (increment 5 — Garage):** [docs/runbooks/05-garage.md](docs/runbooks/05-garage.md)
- **Active handoff (site C):** [SITE_C_GarageCluster.md](SITE_C_GarageCluster.md)
- Config templates: [infra/garage/](infra/garage/)

## Site A — HTML-only website preview

- **Task 1 handoff and worker-a commands:** [SITE_A_HtmlTodoInterface.md](SITE_A_HtmlTodoInterface.md)
- **Page source:** [app/frontend/index.html](app/frontend/index.html)
- Plain HTML only: no CSS/JavaScript, backend, or persistence. Deployment to worker-a
  (`172.16.2.12:8080`) awaits the user's VM verification; this is not the HA stack.
- Local checks: `python3 -m unittest discover -s tests -v` (Python standard library only).

Secrets never go into this repo (security audit S3) — see `.gitignore`.
