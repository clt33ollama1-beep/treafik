# Traefik app portal

Traefik reverse proxy + a portal main page that lists all docker apps with
name, description and host link.

## Start

```bash
docker compose up -d --build
```

| What | URL |
|---|---|
| Portal (main page) | http://portal.taiji.freeddns.org (or http://portal.localhost locally) |
| Traefik dashboard | http://localhost:8080 |
| Sample app (whoami) | http://whoami.localhost |

> `*.localhost` resolves automatically on Windows/macOS/Linux — no hosts-file
> edits needed. The portal also answers on `portal.taiji.freeddns.org`; for
> that to work from outside your LAN, the DNS record for
> `portal.taiji.freeddns.org` must point at your public IP and port 80 must be
> forwarded to this machine. To expose more apps on the domain, add
> `Host(`<sub>.taiji.freeddns.org`)` rules the same way (and DNS records for
> each subdomain, if your provider doesn't support wildcards).

## How the portal builds its list

The portal merges **two sources** (deduplicated by host — `apps.json` wins):

1. **Automatic — Docker provider scan.** The portal mounts the Docker socket
   and lists running containers on every page load. Any container with
   `traefik.enable=true` is picked up; its host comes from the
   `traefik.http.routers.*.rule` label, and its name/description from:

   ```yaml
   labels:
     - app.name=My App
     - app.description=What this app does.
   ```

   Cards found this way are tagged **AUTO**. If the socket is unavailable,
   the scan is skipped and the portal falls back to `apps.json` only.

2. **Manual — `apps.json`.** Entries you add here are tagged **MANUAL** and
   override any auto-discovered app on the same host. Re-read on every
   request, so just refresh the page after editing — no restart needed.

## Add an app

Add it to `docker-compose.yml` (or any compose file on the `proxy` network)
with Traefik labels — it then appears on the portal automatically:

```yaml
myapp:
  image: ...
  networks:
    - proxy
  labels:
    - traefik.enable=true
    - app.name=My App
    - app.description=What this app does.
    - traefik.http.routers.myapp.rule=Host(`myapp.localhost`)
    - traefik.http.routers.myapp.entrypoints=web
    - traefik.http.services.myapp.loadbalancer.server.port=<container port>
```

Or, for an app you don't want to label, add it to `apps.json`:

```json
{
  "name": "My App",
  "description": "What this app does.",
  "host": "http://myapp.localhost"
}
```

## Layout

```
docker-compose.yml      traefik + portal + sample app
traefik/traefik.yml     Traefik static config (providers, entrypoints, dashboard)
apps.json               manual app list + overrides for the portal
portal/                 portal container: scans Docker + renders apps.json as HTML
```