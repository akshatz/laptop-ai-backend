# Cloudflare Tunnel for non-technical users (plan, not done)

Status: **plan only**, nothing applied. Written 2027-01-01. Goal: a one-month trial where family and friends open a normal HTTPS address without installing Tailscale, then switch it off again. Tailscale stays for the admin tools.

## Why

Tailscale works (see the README), but every person must install the app, sign in and keep it on. `ERR_NETWORK_CHANGED` and "page won't open" follow whenever it is off. A tunnel gives one public address instead. The cost is a public login page, so the safety steps below come first.

- Cloudflare Tunnel and Access (free plan, up to 50 users) are free. The **domain** costs about $10 a year; turn off auto-renew if it is only for the trial. Check current limits and prices before committing.
- Cloudflare terminates the HTTPS, so it can see the traffic (chats, documents).

## What in the repo shapes the change

- `OPEN_WEBUI_HOST` is a single host, and the URLs built from it fix the scheme and port (`http://%s:8012` in `custom-frontend-sso.yaml`, `https://…:9443` in compose and Caddy). A domain needs https and no port, so add new variables; don't just change `OPEN_WEBUI_HOST`.
- Attu, opencode and OpenBao also build their URLs from `OPEN_WEBUI_HOST`. Leave it on the Tailscale address so they stay private.
- authentik builds its issuer and email links from the request address (`AUTHENTIK_PUBLIC_URL` in compose). Confirmation emails will carry whatever public address it is given.
- laptop-backend calls authentik server-side. If Cloudflare Access covers the authentik hostname, those calls are blocked unless the OIDC paths are bypassed (phase 3).

## Decisions before starting

1. The domain. Two names on it: `chat.<domain>` and `auth.<domain>`. Keep it neutral (no surname, city or "private"); DNS and certificate logs are public.
2. The tunnel token comes from the Cloudflare dashboard (done by the user, never shared in chat); it goes in `.env` and then OpenBao.
3. Attu, opencode and OpenBao stay Tailscale-only (recommended).

## Phase 1: Cloudflare (user, about 30 min)

1. Buy or move the domain to Cloudflare; wait for the nameservers to go active.
2. Zero Trust → Networks → Tunnels: create a tunnel, copy the token.
3. Public hostnames: `chat.<domain>` → `http://laptop-frontend:8012`, `auth.<domain>` → `http://authentik-server:9000`.

## Phase 2: repo changes (own branch)

1. `devops/docker-compose.yml`: a pinned `cloudflared` service on the networks of `laptop-frontend` and `authentik-server`. Not on `opencode-net`; never touches `ollama`.
2. `.env.example` and `docs/internals/configuration.md`: `PUBLIC_CHAT_URL`, `PUBLIC_AUTH_URL`, `CLOUDFLARE_TUNNEL_TOKEN`. Secrets from the environment, and re-run `openbao/bootstrap.sh` after adding one.
3. Compose: `AUTHENTIK_PUBLIC_URL`, `OPENID_PROVIDER_URL`, `FRONTEND_ORIGINS` read the new variables.
4. `authentik/blueprints/custom-frontend-sso.yaml`: redirect URI `https://chat.<domain>/api/auth/callback`. Keep in sync with `FRONTEND_ORIGINS`.
5. `laptop-frontend/vite.config.ts`: add the chat host to `allowedHosts`; check whether the backend sets `Secure` cookies now that the site is HTTPS.
6. `devops/caddy/Caddyfile`: the `:9443` redirect of `/` goes to the public chat URL. The Caddyfile is a single-file bind mount, so recreate `open-webui-proxy`.

## Phase 3: switch over (one service at a time, `--no-deps`)

1. Recreate `authentik-server authentik-worker laptop-backend laptop-frontend` with `--no-deps`. If OpenBao restarts, run `openbao/auto-unseal.sh`.
2. Re-apply `custom-frontend-sso` in the worker: `docker exec laptop-authentik-worker ak apply_blueprint /blueprints/custom/custom-frontend-sso.yaml`.
3. Start `cloudflared`; check `https://auth.<domain>/-/health/live/`.
4. Cloudflare Access on both hostnames, email allow-list with one-time codes. On `auth.<domain>` add a **Bypass** rule for `/application/o/*` (token, jwks, discovery, userinfo) and `/-/health/*`, or the backend can't exchange login codes.

## Phase 4: tests

1. Sign in from a phone on mobile data, no Tailscale.
2. Full sign-up: prompt → confirmation email (link shows `auth.<domain>`) → login, with a readable address and a strong password.
3. `SIGNUP_APPROVAL=true` holds a new account until an admin approves it (needs the sign-up approval change merged).
4. Password recovery and the TOTP opt-in.
5. Attu, opencode and OpenBao still work over Tailscale.
6. Never open an authentik invite URL to test it: that deletes a single-use invite.

## Phase 5: before inviting anyone

1. `AUTHENTIK_MFA_REQUIRED=true` (the default).
2. `AUDIT_LOG_LEVEL=METADATA` still set.
3. `password-policy.yaml` applied if authentik was upgraded.
4. `docs/family-guide.md` updated: link instead of the Tailscale install steps.

## Rollback (end of trial)

1. `docker compose -f devops/docker-compose.yml stop cloudflared`; delete the tunnel and Access applications in Cloudflare.
2. Restore the old variables, recreate the same services, re-apply the blueprints.
3. Turn off domain auto-renew.

## Risks

- The login page is public. TOTP, Access and approval-only sign-ups are the defence; don't skip phase 5.
- Redirect URI mismatches are the likeliest snag (`redirect_uri` error). Test each blueprint right after applying it.
- `laptop-frontend` runs Vite's development server. Acceptable for family, not hardened.
- Cloudflare sees the traffic.

## Not done yet

Domain not chosen; no Cloudflare account steps; no repo changes beyond this file.
