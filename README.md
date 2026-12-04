# Virtualisation_Projet

3-site high-availability infrastructure (sites A, B, C — 4 VMs each: gw, infra, manager, worker).
Docker Swarm + MariaDB Galera + Garage (S3) + BIND9 DNS + Traefik, with HA failure testing.

- **Roadmap & current state:** [docs/ROADMAP.md](docs/ROADMAP.md)
- **Next step (increment 5 — Garage):** [docs/runbooks/05-garage.md](docs/runbooks/05-garage.md)
- Config templates: [infra/garage/](infra/garage/)

Secrets never go into this repo (security audit S3) — see `.gitignore`.
