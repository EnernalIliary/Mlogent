# ModelScope MCP distribution draft

## Status

This directory contains platform-neutral candidate materials, **not a verified ModelScope-native submission bundle**. On 2026-12-04, the Local Agent inspected the official creation documentation, the signed-in creation form, and an existing Hosted service detail page in read-only mode.

The current creation form exposed GitHub repository, English/Chinese name, Owner, Visibility, and Hosting type fields. Visibility showed **Public only**; no private draft option was observed. The form was not submitted, and no draft, service, or paid instance was created. The existing Hosted service detail page showed Remote and Stdio connection tabs, with Remote labeled Streamable HTTP. Exact observations are recorded in `verification.json`.

The platform paths are now distinguishable from Mlogent integration status:

- **Remote:** ModelScope documentation and UI expose a Streamable HTTP path. Mlogent endpoint acceptance and the complete OAuth/MCP flow have **not** been tested. Keep this as an unsubmitted candidate.
- **Hosted:** The platform offers Hosted deployment, but there is no evidence that a Hosted adapter can preserve each Mlogent user's OAuth subject, profile, ACL, and quota. **BLOCKED**; do not use a shared maintainer credential.
- **Stdio:** The platform's STDIO path is documented and visible in the UI. Mlogent has not been packaged, submitted, or run through ModelScope.

The official `modelscope/modelscope-mcp-server` repository links to an MCP Plaza project and documents transports for that server, but its GitHub description marks it deprecated. It does not define the current third-party publisher form or the per-user OAuth delegation contract. The official `modelscope/mcp-central` repository describes a collection of MCP servers, not the publisher form or its authentication contract. Sources and evidence are recorded in `verification.json`.

## Prepared service details

The candidate service metadata is in `service-metadata.json`. It includes Chinese and English descriptions, the existing Mlogent icon and repository, the public MCP endpoint, OAuth discovery endpoints, and the current Reader tool catalog. This JSON uses the repository's own draft schema; it does not claim to match ModelScope's publisher form schema.

The suggested category (`Developer Tools` / `开发者工具`) and tags are content candidates only; the inspected form did not expose category or tag fields. The repository license is MIT (`LICENSE`). The icon is the selected Mindustry world-processor sprite; upstream artwork remains subject to its upstream terms.

`remote-connection.json` is the standard client-side MCP remote connection shape already documented by Mlogent. It intentionally contains no bearer token or ModelScope credential. A compatible client must complete Mlogent's own OAuth 2.1 authorization-code flow with PKCE S256 and dynamic client registration against `https://mcp.iliary.life`. ModelScope account login, if required, is separate from this upstream Mlogent user authorization.

## Install and connect

The Remote configuration is a client-level candidate, not a confirmed ModelScope import file. Do not submit it through a Public-only creation form. If an explicitly authorized non-public test path becomes available, connect to the endpoint and verify that the client completes Mlogent's per-user OAuth flow before treating the integration as usable.

For local development from a clone, run `python tools/mlog_mcp.py` as a stdio server using the local client configuration format in the main README. Local stdio does not use the public server's OAuth or hosted ACL boundary; do not present it as a substitute for the remote distribution.

The endpoint and issuer are:

- MCP: <https://mcp.iliary.life/mcp>
- OAuth issuer: <https://mcp.iliary.life>
- Protected resource metadata: <https://mcp.iliary.life/.well-known/oauth-protected-resource>
- Authorization server metadata: <https://mcp.iliary.life/.well-known/oauth-authorization-server>

Remote remains **unverified for Mlogent** until endpoint acceptance, OAuth discovery, authorization, token/refresh behavior, MCP initialize, tools/list, and a read-only tools/call have passed end to end. If the platform requires a maintainer token or shared service identity, do not use that mode.

## Hosted decision

**Hosted adapter: BLOCKED pending a verified per-user OAuth delegation contract.** The Mlogent HTTP server maps each issued OAuth access token to its own user and ACL profile. A process-wide ModelScope credential or maintainer token would collapse those identities and bypass Mlogent's user-specific ACL and quotas. No hosted adapter or shared credential is included here.

## Playground source blocker

The existing website is <https://mcp.iliary.life/>. Local inspection identified its deployed static-site directory, but that directory is not a Git checkout and does not establish the authoritative source repository. The Mlogent project source repository is confirmed as <https://github.com/IliaryLS/Mlogent>. What remains unconfirmed is only whether the deployed general landing-page assets under `/www/wwwroot/mlogent-site` are generated from a particular path/build target in that repository or maintained separately. The local workspace and checked `IliaryLS/Mlogent` and `IliaryLS/Mlogent-Ops` repositories did not reveal an authoritative general landing-page frontend path.

The Mlogent checkout has OAuth/MCP backend code (`tools/mlog_oauth.py`, `tools/mlog_mcp_http_profiles.py`) and two MCP Apps under `tools/mlogent/mcp/ui/` (`dashboard.html`, `signature.html`, `style.css`, and `app.js`). `apps.py` registers them as `ui://` resources, and `app.js` talks to the MCP client host through `parent.postMessage` and `ui/initialize`. They are existing MCP Apps, not the general website page source, and cannot be passed off as a browser Playground. The OAuth consent page is generated dynamically by `tools/mlog_oauth.py`; it is not the public landing page. A generic Playground cannot be integrated safely until the authoritative page source path is identified. No second website or duplicate MCP App is created by this bundle.

## Next steps

1. Keep the Remote candidate unsubmitted until a non-public test path is available and explicitly authorized.
2. Verify ModelScope's acceptance of the Mlogent endpoint and the complete per-user OAuth/MCP flow before marking Remote as integrated.
3. Keep Hosted marked BLOCKED unless a documented, tested per-user identity delegation contract preserves Mlogent ACL and quota enforcement.
4. Build and run an Mlogent STDIO package only if that distribution path is still desired; platform support alone is not service validation.
5. Locate the general landing-page source path/build target within the confirmed Mlogent project repository (or establish whether it is maintained separately) before implementing Playground. Do not use MCP Apps or the OAuth consent page as substitutes.
6. Do not publish publicly, create a paid Hosted instance, or change production services without separate explicit authorization.

## Connection notes

- Prefer a ModelScope Remote client that honors MCP OAuth discovery and opens the Mlogent consent/login page. Never ask users to paste a long-lived bearer token into the Playground or listing.
- The OAuth token's mapped Mlogent profile is the authority for `tools/list` and `tools/call`; the Reader catalog in the metadata is only a snapshot. Tool visibility is not a security boundary; the server enforces ACL, limits, and scheduling on every call.
- The account and token ModelScope uses for its own services do not authorize access to Mlogent.
