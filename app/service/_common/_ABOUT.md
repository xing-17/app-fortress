# service/_common

Shared building blocks for every fortress service.

| File | Content |
|---|---|
| `_service.py` | `BaseService`, the lifecycle base class |
| `auth.py` | `TokenAuth`, `Principal`, `AuthError`: bearer token auth |
| `oidc.py` | `OidcAuth`: verifies the JWT an OIDC provider signs (Cloudflare Access, or any provider) |
| `http.py` | `Authenticator` chain, `AuthMiddleware`, `BearerAuthMiddleware`, `JsonResponse` for ASGI services |

Narrative docs (flows, operations, troubleshooting) live in `docs/auth/`.

## BaseService

Base class of all services. It owns the lifecycle state machine and the logging, a concrete service only supplies the resource handling.

```
CREATED/STOPPED -> STARTING -> RUNNING -> STOPPING -> STOPPED
STARTING/STOPPING -> FAILED  (when the hook raises)
```

Provided: `start()`, `stop()`, `health()`, and the properties `setting`, `log`, `state`, `is_running`. Both `start()` and `stop()` are idempotent and thread-safe.

A subclass must:

- set the class attribute `kind: ServiceKind`; the setting passed in must have the same kind, or `__init__` raises `ValueError`
- implement `_start()`: acquire resources and begin serving
- implement `_stop()`: release resources, must tolerate a partially started service
- optionally extend `health()`

## Auth

Two ways to prove who the caller is, both end in the same `Principal`:

| Credential | Verified by | Used by |
|---|---|---|
| `Authorization: Bearer <token>` | `TokenAuth.verify` | local clients, and host services talking to the node |
| `Cf-Access-Jwt-Assertion: <jwt>` | `OidcAuth.verify` | ChatGPT, which can only do OAuth (Cloudflare Access is the OAuth server) |

`AuthMiddleware` picks the path, see [Middleware](#middleware).

### Modules

| Name | Role |
|---|---|
| `AuthSetting` / `TokenSetting` (`app/setting/service.py`) | Bearer config: the token entries (`name`, `token`, `description`, `delegate`) |
| `AccessSetting` / `AccessUserSetting` (`app/setting/service.py`) | Access config: `team_domain`, `audience`, `users` (`email` -> `name`) |
| `TokenAuth` | Returns the secret of an entry (`token`), verifies a bearer token (`verify`) |
| `OidcAuth` | Verifies an Access assertion (`verify`) and maps its email to a `Principal` |
| `Principal` | Immutable caller identity: `name`, `description`, `delegate` |
| `AuthError` | Raised on rejection, the message is always `invalid token`, the real cause is in `.reason` |
| `AuthMiddleware` (`http.py`) | ASGI middleware, runs a chain of `Authenticator`s, puts the principal in `request.state.principal` and the way in `request.state.via` |

### Bearer tokens

A token is the secret of an entry in `services.yaml`, a random string of at least 32 characters (`fortress auth new`). `tokens` is a list of entries, or a mapping `name: secret` / `name: {token, description, delegate}`.

- Rotate: replace the secret and restart.
- Kill: remove the entry and restart.
- `verify` hashes the request token and every secret with SHA-256 (one length, so the length of a secret does not leak), compares each with `hmac.compare_digest` and does not return early.
- A host's token for a node can be derived instead of written: give the node `secret` and the host `nodes[].secret` (the same value). Each host kind gets its own token, `HMAC-SHA256(secret, "fortress:v1:host:<kind>")` in hex: `mcphost` (with `delegate`) and `webhost`. The node adds those two entries to `auth.tokens` unless an entry of that name is already written; a host uses its derived token only when `nodes[].token` is empty. Use a different secret for every node. Rotating the secret replaces every host token of that node at once, restart the node and its hosts.
- Without `secret`, a host's token is written once with a YAML anchor: `&node_mcphost` on the node's entry, `*node_mcphost` in `nodes[].token`.
- The old `masterfile` key is rejected with an error, so an old file is not silently read as "no tokens".

### Delegation

A token with `delegate: true` may send `X-Fortress-Caller: <name>` to act for a caller already authenticated by the host service. The principal becomes `<token>:<caller>`, and the delegated principal does not inherit `delegate`. The caller name must match `^[a-z0-9][a-z0-9-]{0,31}$`. Any other token sending that header is rejected, and so is every Access identity.

### OIDC (Cloudflare Access or another provider)

Cloudflare Access sits in front of the host as the OAuth server. For each request it lets through it adds `Cf-Access-Jwt-Assertion`, a JWT signed with the keys the team publishes at `https://<team_domain>/cdn-cgi/access/certs`.

`OidcAuth.verify` accepts an assertion only when all of these hold:

- the signature is valid for a published key (`jwks_url`), algorithm RS256 only (`none` and HS256 are rejected)
- `exp`, `iat`, `iss`, `aud` are all present, with 10 seconds of clock leeway
- `iss` is the setting's `issuer` and `aud` is the audience of the application
- `email` is present and (lowercased) one of `setting.users`; a service token has no email and is rejected

The result is `Principal(name=<users[].name>, description="OIDC")`.

`team_domain` is the Cloudflare shorthand: it stands for `issuer: https://<team_domain>` and `jwks_url: https://<team_domain>/cdn-cgi/access/certs`. Another provider gives `issuer` and `jwks_url` (both https) instead, the issuer is compared with `iss` as written, a trailing slash included. The JWT comes in `Cf-Access-Jwt-Assertion`, or in `Authorization: Bearer` when it is JWT-shaped (three base64url segments, an access token of another provider; a static token is hex and never matches). The header wins when both are there. A JWT-shaped bearer value that fails verification is rejected and never tried as a static token. The access token must carry `email` and an `aud` equal to the host's `audience`; ChatGPT sends the MCP URL as `resource`, so for another provider set `audience` to that URL.

Keys are fetched on first use and cached for 1 hour, an unknown key id refreshes the cache, a fetch has a 5 second timeout. A fetch that fails rejects the request, so no keys never means open. `AuthError.reason` carries only the exception class name, because a PyJWT message may quote the token.

### Middleware

`AuthMiddleware(app, chain, log, public_paths=frozenset({"/health"}), public_prefixes=(), delegation=True, unauthenticated=None, label="auth", challenge="Bearer")`

An `Authenticator` has `via` and `authenticate(request)`: it returns a `Principal` when the request carries its kind of credential, `None` when not (the next one is tried), and raises `AuthError` when the credential is bad.

| Authenticator | Credential | Where |
|---|---|---|
| `OidcAuthenticator(access)` | `Cf-Access-Jwt-Assertion`, else a JWT-shaped `Authorization: Bearer` | `_common/http.py` |
| `BearerAuthenticator(auth)` | `Authorization: Bearer <token>` | `_common/http.py` |
| `LoopbackAuthenticator()` | none: the person is at this machine (loopback connection and `Host`, no proxy header) | `webhost/service/auth.py` |

```
lifespan, public path or prefix          -> pass
chain, in order                          -> the first authenticator that finds its credential decides
                                            a bad one is 401 and never falls back to the next
no credential                            -> 401 (or `unauthenticated(request)` when given)
delegation and X-Fortress-Caller         -> delegation rules, or pass the principal as is
```

`BearerAuthMiddleware(app, auth, log, public_paths, access=None, resource_metadata_url=None)` is `AuthMiddleware` with the chain `[OidcAuthenticator?, BearerAuthenticator]`, what node and mcphost use. `WebAuthMiddleware` (webhost) adds the Host and Origin checks and uses `[OidcAuthenticator?, LoopbackAuthenticator]` without delegation, so the web console has no login page and no session: Access signs people in, and a browser on the machine itself is let in as `local`. A tunnel connects from loopback too, so a request with `CF-Connecting-IP`, `CF-Ray`, `X-Forwarded-For` or `Forwarded` is never local.

- `OidcAuth.verify` fetches keys over the network, so it runs in a thread pool.
- A rejected caller always sees `401 {"error": "unauthorized"}` with `WWW-Authenticate: Bearer`, or `Bearer resource_metadata="<url>"` when `resource_metadata_url` is given (then `/.well-known/oauth-protected-resource*` is also served without a credential, the document itself is built by mcphost). The real reason (`missing`, `malformed`, `mismatch`, `delegation denied`, `malformed caller`, `access keys unavailable`, `access assertion <ErrorClass>`, `access identity missing`, `access identity not allowed`) goes only to the `<label> rejected` audit log entry, with `path` and `client`.
- `access` is imported only for type checking, a service that does not use it does not need PyJWT (`pyjwt[crypto]` is a dependency of mcphost).

### Usage

Bearer tokens:

```python
from app.service._common import AuthError, Principal, TokenAuth
from app.service._common.http import BearerAuthMiddleware
from app.setting.service import AuthSetting

auth = TokenAuth(AuthSetting(tokens={"analyst": "<at least 32 characters>"}))

principal = auth.verify("<token>")  # Principal, or raises AuthError

app = BearerAuthMiddleware(asgi_app, auth=auth, log=log)
```

With Cloudflare Access:

```python
from app.service._common.oidc import OidcAuth
from app.setting.service import AccessSetting

access_setting = AccessSetting(
    team_domain="<team>.cloudflareaccess.com",
    audience="<AUD tag of the Access application>",
    users=[{"email": "me@example.com", "name": "me"}],
)

app = BearerAuthMiddleware(asgi_app, auth=auth, log=log, access=OidcAuth(access_setting))
```

`OidcAuth(setting, keys=...)` takes any object with `get_signing_key_from_jwt(token)`, which is how the tests sign assertions with a local RSA key (`tests/assertions.py`).

Client call:

```bash
curl -H "Authorization: Bearer <token>" http://127.0.0.1:<port>/...
```

CLI for the token side:

```bash
fortress auth new   # print a random secret, put it in `tokens`
```

### Tests

```bash
pytest app/service/_common/tests
```

`test_auth_unit.py` covers the tokens and the CLI. `test_oidc_unit.py` covers the assertion checks and the middleware priority rules.
