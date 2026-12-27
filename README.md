# Traefik app portal

Traefik reverse proxy + a portal main page that lists all docker apps with
name, description and host link.

## Start

```bash
docker compose up -d --build
```

| What | URL |
|---|---|
| Portal (main page) | http://portal.localhost |
| Traefik dashboard | http://localhost:8080 |
| Sample app (whoami) | http://whoami.localhost |

> `*.localhost` resolves automatically on Windows/macOS/Linux — no hosts-file
> edits needed. To use a real domain instead, change the `Host(...)` rules in
> `docker-compose.yml` and add DNS entries pointing at this machine.

## Add an app

1. **Route it through Traefik** — add labels to the service in
   `docker-compose.yml` (or any compose file on the `proxy` network):

   ```yaml
   labels:
     - traefik.enable=true
     - traefik.http.routers.myapp.rule=Host(`myapp.localhost`)
     - traefik.http.routers.myapp.entrypoints=web
     - traefik.http.services.myapp.loadbalancer.server.port=<container port>
   ```

2. **List it on the portal** — add an entry to `apps.json`:

   ```json
   {
     "name": "My App",
     "description": "What this app does.",
     "host": "http://myapp.localhost"
   }
   ```

   The portal reads `apps.json` on every request — just refresh the page,
   no restart needed.

## Layout

```
docker-compose.yml      traefik + portal + sample app
traefik/traefik.yml     Traefik static config (providers, entrypoints, dashboard)
apps.json               app list shown on the portal (single source of truth)
portal/                 portal container: renders apps.json as HTML
```