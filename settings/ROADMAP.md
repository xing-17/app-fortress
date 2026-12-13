# Auth and settings roadmap

Goal: ChatGPT, Claude and the web console reach the hosts, deployable on Cloudflare-fronted EC2 or Alibaba Cloud, with less to configure and less code to carry. Security requirements are relaxed on purpose (a few users, a few machine tokens).

## Target

```
ChatGPT / claude.ai ──OAuth──► gateway (Cloudflare Access, or any OIDC) ──JWT──► host: OidcAuth
browser ──────────────login──► gateway ────────────────────────────────JWT──► host: OidcAuth
Claude Code / Codex / CLI ──static token──► host
host ──static token + X-Fortress-Caller──► node
```

Two kinds of credential: an OIDC JWT for people and AI clients, a static random token for machines. No master key, no derived tokens, no login page, no session store.

## Decisions

- Cloudflare is only a proxy or tunnel, so EC2 and Alibaba Cloud both work. Mainland Alibaba regions need ICP and have unreliable Cloudflare routing, prefer Hong Kong or overseas regions.
- The identity provider is swappable through generic OIDC, never write our own OAuth server.
- ChatGPT and claude.ai connectors can only do OAuth. Verify their current requirements (dynamic client registration, metadata endpoints) before choosing a non-Cloudflare provider.
- Static tokens are written in `services.yaml` (it is gitignored), no `${ENV}` expansion. A token shared by a node and its host is written once with a YAML anchor. Add a `token_file` field only if a secret store needs it.
- Breaking change on purpose: the old `masterfile` / `tokens` shape is dropped, not kept in parallel.

## Phases

Each phase is one or more commits, tests and `_ABOUT.md` / `docs/auth/` updated in the same commit.

### 1. Settings without duplication
- [x] Top-level `access` (`team_domain`, `users` as `name: email`), written once (named `access`, `identity` is taken by the cloud identities of `app/resource`).
- [x] Per-host `access` shrinks to `audience`.
- [x] Defaults for `dra`, token `version`, `revoked` already exist, the yaml only states what differs.
- [x] Drop the `chatgpt` token of mcphost. The `webhost.auth` browser token went in phase 5.

### 2. Static machine tokens
- [x] `AuthSetting`: `tokens: {name: secret}` or `{name: {token, delegate}}`, `SecretStr`, minimum length 32.
- [x] `TokenAuth` shrinks to compare with `hmac.compare_digest` over every entry, same `Principal`, same delegation rules, same `AuthError` reasons.
- [x] Remove the master key file, HMAC derivation, `version`, `expires`, `revoked`, hot reload and their tests.
- [x] CLI (`app/cline.py`): `auth init|list|show` replaced by `auth new` (print a random token).
- [x] The host's token for a node and the node's entry share one YAML anchor in `services.yaml`.

### 3. One middleware, one authenticator chain
- [x] `Authenticator` protocol: `authenticate(request) -> Principal | None`, raises on a bad credential.
- [x] One `AuthMiddleware(chain=...)` holds the priority logic. `BearerAuthMiddleware` and `WebAuthMiddleware` stay as thin wrappers that build the chain.
- [x] Keep: a bad assertion is rejected and never falls back to bearer, uniform `401`, real reason only in the audit log, `X-Fortress-Caller` rules.

### 4. Generic OIDC
- [x] `AccessAuth` becomes `OidcAuth` (module `oidc.py`), RS256 only, same checks as today. No `user_claim`: the identity is always `email`.
- [x] Cloudflare Access is one configuration of it (`issuer` = `https://<team>.cloudflareaccess.com`).
- [x] The top-level `access` and a host's `access` take `issuer` / `jwks_url` instead of `team_domain`, `team_domain` stays as the shorthand for Cloudflare.
- [x] Read the JWT from `Authorization: Bearer` too (JWT-shaped values only, a bad one never falls back to a static token), and serve the OAuth protected resource metadata when `mcphost.resource` is set (the 401 points at it), so ChatGPT and Claude can use a provider other than Cloudflare. Not yet checked against a real provider, see phase 6.

### 5. Web console without own login
- [x] Removed `/login`, `/logout`, `SessionStore`, the cookie, `safe_next`, the login template and `webhost.auth`.
- [x] Without Access, only this machine is let in (`LoopbackAuthenticator`, principal `local`), a connection from afar gets 401.

### 6. Deployment
- [ ] Document EC2 + `cloudflared` and Alibaba Cloud (overseas region) setups, with the `public_hosts` each needs and how `services.yaml` reaches the machine.
- [ ] Check ChatGPT and Claude connectors end to end against a deployed host, behind Cloudflare Access and behind a non-Cloudflare provider (DCR or CIMD, `email` and `aud` in the access token).
- [ ] Decide on a fallback provider if Cloudflare is not usable in a region.

## Order and risk

1 and 2 are independent, do 1 first (smallest, unblocks 4). 3 before 4 and 5. 4 and 5 can ship separately. Run `pytest app` and `ruff check app` after every phase, and update `app/service/_common/_ABOUT.md`, `docs/auth/*` in the same commit.

## Out of scope

Roles and permissions beyond the user allowlist, token expiry, audit storage, multi-tenant isolation.
