# Round 005: Docker build environment audit

For the project owner and whoever will provide a build machine. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, D1.

**Status: PENDING_DOCKER.** No container runtime exists on this machine. Nothing was installed,
because installing system software was not authorised. No build is claimed anywhere in this
round.

## 1. What was checked (2026-11-18, on the development machine)

| Item | Finding | How checked |
| --- | --- | --- |
| Docker CLI | **absent** (`docker` not on PATH) | `command -v docker` |
| Docker Desktop | **absent** (`C:\Program Files\Docker` does not exist) | directory listing |
| Docker Compose | **absent** (`docker-compose` not on PATH; no `docker compose` without Docker) | `command -v docker-compose` |
| Other runtimes | Podman **absent**, nerdctl **absent** | `command -v` |
| WSL | **not installed** ("The Windows Subsystem for Linux is not installed") | `wsl.exe -l -v` |
| Operating system | Windows 11 Pro | CIM query |
| CPU | 13th Gen Intel Core i7-13700K | CIM query |
| Memory | 64 GB (68,410,646,528 bytes) | CIM query |
| GPU | NVIDIA GeForce RTX 3060, 12,288 MiB, driver 610.88 | `nvidia-smi` |
| Free storage | C: about 628 GiB free; E: (the project drive) about 98.6 GiB free | PowerShell `Get-PSDrive` |
| Network access | PyPI and the OSV vulnerability service were reachable (the dependency scan ran) | `pip install` into a scratch venv; `pip-audit` |
| Build permissions | not testable without a runtime | — |

## 2. What a build machine needs

- A Linux host or VM (x86_64), or Windows with WSL 2 and Docker Desktop. The image targets
  `linux/amd64`, base `python:3.13.14-slim-bookworm`.
- Docker Engine 24 or later with BuildKit, and Docker Compose v2.
- About 15 GB free for build layers and caches. The image itself holds no model weights.
- Network access to the base image registry and PyPI, or a mirror.
- A vulnerability scanner that can scan images, for example Trivy or Grype. The choice is the
  owner's or operator's.
- For GPU inference later: the NVIDIA Container Toolkit. **Not needed now**, because no model is
  packaged.

The build procedure is in `ROUND005_DOCKER_BUILD_REPORT.md` §3.
