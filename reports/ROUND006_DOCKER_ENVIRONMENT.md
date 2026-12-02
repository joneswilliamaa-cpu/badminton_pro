# Round 006: Docker environment

For the project owner and whoever provides the build machine (decision 8). Date: 2026-11-20.
Task BADMINTON-PRODUCTION-READINESS-006, H1.

**Status: PENDING_DOCKER.** Rechecked this round on the development machine:

| Item | Finding |
| --- | --- |
| Docker CLI, Docker Desktop, Docker Compose | absent (`command -v` finds none; `C:\Program Files\Docker` does not exist) |
| Podman, nerdctl | absent |
| WSL | not installed |
| Installed by this round | nothing (installing system software was not authorised) |
| Host | Windows 11 Pro, i7-13700K, 64 GB RAM, RTX 3060 12 GB |

What a build machine needs is unchanged from `ROUND005_DOCKER_ENVIRONMENT_AUDIT.md` §2:
- Linux x86_64, or Windows with WSL 2 and Docker Desktop;
- Docker Engine 24 or later with BuildKit, and Compose v2;
- about 15 GB free;
- registry and PyPI access;
- an image vulnerability scanner.

The build procedure is in `ROUND006_DOCKER_BUILD_RESULTS.md` §3.
