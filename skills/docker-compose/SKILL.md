---
name: docker-compose
description: "Compose files and Dockerfiles the owner's way: named volumes, health checks that work, start order, hardening, and checking a file without starting it. Use when writing or reviewing compose.yaml, a Dockerfile, a health check or a local database container."
---
# Docker Compose

`docker compose up`, `start`, `run` and `restart` start servers, bind ports and write into volumes, so they are the owner's step
unless he asked for it. Checking a file does not need them:

```bash
docker compose config --quiet      # schema and interpolation, exits non-zero on an error
docker compose config --services
docker compose build               # when he wants the image checked; starts nothing
```

Say what still needs a real start: health checks passing, ports reachable.

## File shape

- `compose.yaml`, or the repository's existing `docker-compose.yml`. No top-level `version:`.
- Pin third-party images to a major.minor tag (`mongo:8.0`), never `latest`. MongoDB 7.0 ends in August 2027.
- Data in named volumes; source code in bind mounts only for hot reload.
- `env_file: .env` plus `environment:` for values that are not secret. Commit `.env.example`, never `.env`.
- Publish only the ports a person needs. Services reach each other by service name (`mongodb://mongo:27017/app`).

```yaml
services:
  mongo:
    image: mongo:8.0
    volumes: [mongo-data:/data/db]
    healthcheck:
      test: ["CMD", "mongosh", "--quiet", "--eval", "db.adminCommand('ping').ok"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 20s
  api:
    build: ./server
    env_file: .env
    depends_on:
      mongo: { condition: service_healthy }
    healthcheck:
      test: ["CMD", "wget", "-qO-", "http://localhost:3000/health"]
      interval: 15s
      timeout: 5s
      retries: 3
volumes:
  mongo-data: {}
```

## Traps

- `depends_on` without `condition: service_healthy` orders the start, not the readiness.
- The health check command must exist inside the image: `wget` is in Alpine and BusyBox, `curl` often is not. The health route is
  cheap and does not touch every dependency.
- Never mount `/var/run/docker.sock` into a service.

## Images and hardening

Multi-stage: copy `package.json` and the lockfile, install, then copy the source and build, so that a code change does not install
again; last, copy only the runtime output and production dependencies into a slim final stage. A cache mount keeps npm's downloads
between builds even when the lockfile changes (BuildKit; Coolify uses it too):

```dockerfile
RUN --mount=type=cache,target=/root/.npm npm ci
```

Run as a non-root `USER`. `.dockerignore` excludes `node_modules`, `.env`, `.git` and build output. For anything public:
databases on a network with `internal: true`, `read_only: true` with explicit writable mounts, `cap_drop: [ALL]`.
