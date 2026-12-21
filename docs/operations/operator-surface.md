# Workspace Governance Control Fabric Operator Surface

## Purpose

This is the primary operator instruction surface for the future
Workspace Governance Control Fabric runtime.

The authoritative workflow contract lives in:

- <https://github.com/mfshaf7/workspace-governance/blob/main/contracts/governance-control-fabric-operator-surface.yaml>

This repo implements that contract. It does not redefine workspace policy,
deployment authority, security acceptance, or ART mutation behavior.

## Current State

The repo is still in bootstrap state. The operator surface is intentionally
defined before implementation so the first runtime code does not invent a
different workflow.

Only the bootstrap status, core-library source snapshot ingestion, manifest
graph ingestion, fabric-local graph persistence helpers, read-only graph query,
validation planning, core-library validation execution, receipt inspection,
operator-readiness decisions with local ledger events, lifecycle retention
planning and confirmed cleanup, compact metrics and correlation ids,
core-library policy admission, core-library runtime governance records,
core-library evidence projection surfaces, broker-context ART readiness
projection, ART evidence packet projection, and local-k3s dev-integration API
access are implemented now. Treat the remaining CLI commands and API routes
below as the minimum required interface contract for later slices, not as
currently available runtime commands.

## Authority Boundaries

- `workspace-governance` owns contracts, schemas, workspace-root guidance,
  routing rules, maturity rules, and generated governance artifacts.
- `workspace-governance-control-fabric` owns runtime implementation for
  validation planning, readiness evaluation, receipts, ledger events, API,
  worker, and CLI.
- `platform-engineering` owns deployment state, release gates, version pinning,
  promotion, and runtime adoption.
- `security-architecture` owns security standards, findings, review criteria,
  and security acceptance posture.
- `operator-orchestration-service` owns broker-backed operator workflows,
  OpenProject adapters, ART writes, blockers, Review Packets, and completion
  evidence transport.

The fabric may create local/runtime snapshots, plans, receipts, decisions, and
ledger events. It must route authority mutation to the owning system.

## Operator Flow

Use this flow for the currently implemented local CLI surface:

1. Check fabric status.
2. Inspect the manifest graph for the repo, component, or ART scope.
3. Inspect compact source snapshot status for authority refs, source kinds,
   missing sources, and local source roots.
4. Plan validation for a workspace, repo, component, ART, or changed-file
   scope.
5. Run the bounded local check and emit a receipt.
6. List receipt metadata instead of rereading raw output.
7. Inspect a specific compact receipt without reopening raw artifacts.
8. Evaluate local readiness for known workspace, repo, component, and operator
   surface targets under a named profile, recording a fabric-local ledger event.
9. Evaluate broker-owned ART context before mutation when the work is
   delivery-ART closeout or readiness sensitive.
10. Generate compact ART completion or Review Packet evidence packets from
   WGCF receipts.
11. Plan fabric-local retention before `.wgcf` artifacts, receipts, or ledger
   files grow too large.
12. Apply retention only with explicit confirmation, preserving ledger exports
   before compaction.
13. Inspect receipt metrics and correlation ids when tracing validation or
   readiness decisions.
14. Use artifact and ledger references for handoff or audit.

For Prototype-to-Delivery ingress, OOS submits the exact committed Prototype
Delivery packet to `POST /v1/readiness/prototype-ingress`. Treat `allow` as
readiness evidence only. WGCF does not mutate Prototype, Delivery, or ART, and
the reconciler has read-only access to the immutable receipt endpoint.

For a Delivery Catalog Owner Repo value, OOS submits the repository identity,
Catalog value key, and expected `contracts/repos.yaml` digest to
`POST /v1/readiness/repositories`. WGCF returns `ready`, `not_admitted`,
`retired`, `stale`, or `contract_mismatch` after checking that exact authority
version and the matching repo rule. Only `ready` includes the OOS reference.
WGCF does not create or change repositories and does not write Catalog state.

For repository custody, OOS submits the canonical
`repository_custody_request` to `POST /v1/readiness/repository-custody`. WGCF
validates its canonical digest, exact pinned policy reference, supported
readiness action, approval reference, and secret-free artifact references.
`link-existing` permits provider readback only. `provision-new` additionally
requires the approved GitHub organization scope and every explicit baseline
setting; its allowed decision returns those exact settings with
`create-provider` as the next action. Neither result mutates a provider or
custody. The immutable decision is retrieved from
`GET /v1/readiness/repository-custody/{decision_token}`.

Normal custody readiness additionally requires the reviewed WGCF bundle's
source activation, the `dev-integration` runtime profile and explicit
`WGCF_REPOSITORY_CUSTODY_READINESS_ENABLED=true` from Platform. The manifest
pins Security's bounded link/provision activation review. An environment flag
alone cannot activate it. The upstream policy's fixed `contract-only` field
remains unchanged; repository lifecycle is a separate, still-denied gate.
Contract loading or generic `/readyz` does not prove the configured factory or
an actual Console custody request. Commission only through the existing
complete-runtime Platform procedure after exact-source Security acceptance.

For an archive or unarchive review, the authenticated OOS caller reads
`GET /v1/readiness/repository-lifecycle/impact/{repository_id}/{action}`.
The service requires one active GitHub registration by immutable ID. It checks
the committed workspace inventory and the current installation's private
records. Repository references and ownership links from products and
components count once per non-retired record. Private consumer names stay
inside the service. The response includes the target, counts and a digest
binding the action, registration and links. A new decision and reuse of an
existing decision both require a matching assessment. Missing inventory,
a conflicting registration or stale counts prevent the action.

For repository lifecycle work, OOS submits the canonical
`repository_lifecycle_request` to
`POST /v1/readiness/repository-lifecycle`. WGCF checks the exact custody policy
binding, immutable repository identity, current custody and provider versions,
impact counts and disposition, action-specific confirmations, reversal
evidence, and provider authority. An allowed decision identifies exactly one of
`apply-workspace-custody`, `archive-provider`, `unarchive-provider`,
`retire-workspace-record`, or `restore-workspace-record`. `defer` returns
`requires-action`; stale, conflicting, unauthorized, unsupported, unavailable,
or inconsistent requests fail closed. Every decision records
`downstream_mutation: none` and performs no mutation. The immutable decision is
retrieved from
`GET /v1/readiness/repository-lifecycle/{decision_token}`.

The WGCF lifecycle manifest and the matching Platform deployment must both
enable archive and unarchive for the reviewed dev-integration release. The
upstream custody contract defines the policy and grants no general activation.
Sandbox tests may inject the service before activation. OOS owns the later command lifecycle, provider
or workspace readback, custody mutation, reversal, terminal receipts, and
immutable history.

### Workspace Intake Readiness

OOS uses `POST /v1/readiness/workspace-intake` with the existing
`x-wgcf-caller-id` and `x-wgcf-caller-secret` authentication. Direct Console
access is not authorized. The bounded 64 KiB body follows
[`evaluation.schema.json`](../../contracts/workspace-intake/evaluation.schema.json):

- `evaluation_id`: unique evaluation attempt identity
- `session_ref` and `execution_ref`: OOS-owned workflow bindings
- `authority_revision`: exact merged Workspace Governance commit
- `request` and `decision`: unchanged, digest-bound Workspace Intake v2 artifacts
- `evaluation_digest`: workspace-canonical-json-v1 digest omitting this field
- `schema_version: 1`: evaluation transport version, distinct from intake v2

WGCF validates the operator decision; it does not invent or accept a decision
on the operator's behalf. Caller authentication establishes the OOS service
boundary, not independent verification of a human's credentials or Security
evidence. OOS must preserve the accepted operator and Security artifact chain.

The response contains `receipt` and `ledger`. Receipts follow
[`readiness.schema.json`](../../contracts/workspace-intake/readiness.schema.json)
and bind the exact input digests, workflow references, issuer, implementation
revision, authority revision, and every consumed authority file digest.
Only references and findings are stored, not source briefs or credentials.

Physical repository checks run against the exact direct-child source root
visible to WGCF, not the operator host's filesystem. Platform must expose the
committed owner checkout read-only; bootstrap completion alone does not make a
new host directory visible inside this service. The Git probe uses per-command
trust for only that bounded root, disables hooks/fsmonitor, and ignores ambient
Git configuration. A distinct runtime UID is supported without global wildcard
trust. Missing source, parent-repository fallback and workspace-escaping links
remain denied. Visibility is not app acceptance, admission or active Inventory.

An `allowed` outcome identifies `prepare-reviewed-source-change`, or
`read-merged-record` when the exact mutation was already applied. Neither is
a successful intake mutation. Source validation, exact-head review, human
merge, and digest-matching merged readback remain mandatory.
`requires-action` preserves a deferred operator decision. Other denied
results include corrective next actions. No result activates a runtime or
promotes active inventory.

Read the immutable receipt using
`GET /v1/readiness/workspace-intake/{receipt_token}`, where the token is the
receipt digest without `sha256:`. Reads are bound to the originating caller.
An exact retry reuses the receipt across service restarts. Reusing an evaluation
ID with different content, caller, session, or execution returns HTTP 409.
Re-evaluation after authority or request changes requires a new evaluation ID.
Historical receipt reads and retries do not refresh readiness; OOS must compare
the recorded authority revision before source preparation.

Malformed artifacts or digest mismatches return 422, unauthorized calls 401/403,
oversized requests 413, absent receipts 404, and untrusted authority or failed
durable storage 503. Failed storage never returns a successful receipt.

Authority is read through Git from the configured
`WGCF_WORKSPACE_GOVERNANCE_REPO_ROOT` at `refs/remotes/origin/main`.
The service performs no fetch, checkout, branch, file write, or merge.
The deployment owner must refresh that trusted ref; WGCF cannot prove remote
freshness from an offline checkout. In the commissioned Console record-cache
lane, Platform enables `WGCF_RECORD_AUTHORITY_FRESHNESS_REQUIRED=true` and
maintains a regular, bounded `.git/console-record-authority.json` checkpoint in
its private Studio and Workspace Governance clones. The checkpoint binds
`schema_version: 1`, `owner_repo`, `trusted_ref: refs/remotes/origin/main`,
`reviewed_revision`, `record_revision`, `observed_at`, and `valid_until`. The
window is at most ten minutes, the observed time may not exceed thirty seconds
in the future, the record revision must equal the trusted ref, and reviewed
source must be its ancestor. Every current Intake, Inventory, Publication,
Landing, Maturity and Closure snapshot requires that fresh binding. The legacy
repository file reader additionally requires a clean checkout at the same
record revision. Missing, malformed, stale, rewritten, or conflicting evidence
returns the existing unavailable outcome, not a readiness approval. Existing
historical receipt reads remain historical and do not refresh readiness.
WGCF does not create, fetch, advance, or repair these snapshots. Platform alone
admits record-only advancement against the reviewed code/schema boundary.
Outside that explicitly commissioned lane the existing reader contract is
unchanged. Contract changes still fail closed until a
reviewed bundle update. Repository admission additionally observes required
owner files and repository presence under that checkout's workspace parent;
those observations are explicit, not a provider or repository-custody claim.

The source capability is pinned to the merged Workspace Intake and Active
Inventory operation contract from ART #1206. Normal runtime availability is
fail-closed and requires the registered `refinement-catalog` composition to
activate all three Workspace operation readiness flags together. The profile
also requires its exact composition-projected OOS caller credential and an
explicitly selected, clean Workspace Governance checkout whose `HEAD` equals
`refs/remotes/origin/main`. Profile `up` and `status` prove the authenticated
Intake, Inventory promotion, and Inventory lifecycle routes directly; generic
API health does not establish this boundary. Migration `0008_workspace_intake`
adds only immutable evaluation evidence storage. The current Security and
Platform repair gates must approve and compose these settings before use. For
rollback, disable the complete three-route boundary and revert the
implementation; retain existing receipts and ledger history.

### Active Inventory Promotion Readiness

OOS submits one digest-bound promotion evaluation to
`POST /v1/readiness/workspace-inventory` using the existing authenticated WGCF
caller headers. Direct Console access is not authorized. The request binds an
exact merged Workspace Governance revision, OOS session and execution refs,
and the authority-owned `workspace-inventory-promotion-request` artifact.

WGCF reads `contracts/intake-register.yaml` and the target repository, product,
or component inventory from the configured committed Git ref. It checks exact
entry versions and digests, admitted status, target identity, absence from
active inventory, typed active-record content, compatibility aliases, approval
references, and mutation identity reuse. Source drift returns `stale`; policy
or content failures return `blocked`; only an exact current request is `ready`.

Routine new repository registration also requires exact provider custody,
preserved admitted class/Security classification, a described source-only owner
boundary and the existing `covered-by-owner-repo` / `product-runtime-source`
posture. Unsupported shared/control or Security-bound owners return
`source-registration-review-required` before source preparation, retaining
their admitted Intake. They require explicit reviewed registration, not an
inferred rule, hidden operator repair or fabricated readiness. WG owns the
complete companion transaction; WGCF does not write or approve instructions.

The response contains `readiness` and `ledger`. `readiness` is the exact
Workspace Governance `workspace-inventory-promotion-readiness` artifact, not a
WGCF-owned canonical record. `GET /v1/readiness/workspace-inventory/{token}`
returns immutable caller-scoped readback, where `token` is the readiness digest
without `sha256:`. Exact retries reuse stored evidence; conflicting reuse of an
evaluation identity returns 409. Missing or already-active targets and malformed artifacts return
422, unauthorized calls 401/403, oversized requests 413, absent readback 404,
and untrusted authority or storage failure 503.

The source capability uses the same exact #1206 operation-contract binding and
complete registered-composition gate as Workspace Intake. Inventory promotion
cannot be enabled independently: all three readiness flags, the exact projected
OOS caller credential, the landed clean authority checkout, and authenticated
route proof are mandatory. Migration `0009_workspace_inventory` adds immutable
evaluation storage only. WGCF does not fetch, mutate YAML, create a branch or
pull request, merge, or claim Security approval. OOS #1208 owns those workflow
steps, while the current Security and Platform repair items gate runtime
composition.

### Active Inventory Lifecycle Readiness

Repository readiness preserves explicit `provider_repository` bindings from
Workspace Governance. Proposed Intake does not require a local checkout and
does not admit ordinary source work. Promotion preserves the exact admitted
provider binding; later updates may change reviewed `full_name` coordinates but
cannot remove/substitute the immutable provider/id pair or reuse it under another
workspace key. Legacy records without explicit coordinates remain valid.
These are non-mutating checks, not bootstrap credentials or provider authority.
The staged bundle pin is source preparation until the coordinated owner landing,
actual merged-source rebind, Security acceptance and Platform commissioning.

OOS submits a digest-bound lifecycle evaluation to
`POST /v1/readiness/workspace-inventory-lifecycle`. The request names one
existing repository, product, or component and one `update`, `suspend`,
`restore`, or `retire` action. WGCF compares it with the committed inventory,
append-only lifecycle history, record version and digest, current posture, and
the pinned Workspace Governance lifecycle policy.

Only exact, currently valid requests return `ready`. Stale authority or source
bindings, illegal transitions, invalid update values, incorrect restore-event
bindings, reused request identities, and reused idempotency keys return
`blocked` with deterministic findings. The response is the authority-owned
`workspace-inventory-lifecycle-readiness` shape. Caller-scoped immutable
readback is available at
`GET /v1/readiness/workspace-inventory-lifecycle/{token}`.

Source-only posture changes retain their derived rule, routing and conservative
context boundary through WG's transaction. A core/control-owner posture change
returns `control-owner-lifecycle-review-required` for explicit routing/policy
review; source-only updates cannot silently become privileged owners. Existing
legacy identities and ordinary source work are not re-admitted by this rule.

Evaluation never changes canonical inventory or history. Workspace Governance
owns the reviewed source mutation and append-only event; OOS owns orchestration,
review, merge observation, and reconciliation. The source capability uses the
exact #1206 operation contract and the same complete registered-composition
gate as the other Workspace operation routes. Lifecycle readiness cannot be
enabled independently, and `status` fails unless all three authenticated routes
are available through the exact projected identity and landed authority
checkout. The current Security and Platform repair items must approve and
compose those settings. Migration `0010_inventory_lifecycle` stores immutable
evaluation evidence only.

### Workspace Continuity Projection

The Console reads `GET /v1/projections/workspace-continuity` with its dedicated
WGCF read credential. The route returns the committed Workspace Registry,
remaining Intake entries, verified lifecycle heads, and latest Product
Publication readiness using the same canonical identities.

Operator interpretation is deliberately narrow:

- `projection_state: current` means the committed authority and stored evidence
  were internally consistent enough to publish the read model;
- `publication_readiness.control_state: current` is actionable only when its
  own `actionable` field is true;
- `stale` requires a fresh OOS-owned readiness evaluation; and
- `unavailable` means no readiness evidence exists and never implies success.

A 401 indicates the Console reader credential is absent or wrong. A 503 means
the authority checkout, database, identity continuity, lifecycle chain, or
stored readiness cannot be trusted. The operator should repair that owner
boundary and retry; the route has no mutation or publication fallback.

The packaged API binds its response schema with
`WGCF_WORKSPACE_CONTINUITY_SCHEMA_PATH`. The image sets that value to
`/app/schemas/workspace-continuity-projection.schema.json`; a missing, relative,
or invalid binding is a 503 contract failure and must not be bypassed.

The projection reads only the latest readiness record for each canonical
product. It does not expose raw artifacts, issue readiness, mutate Workspace
Governance, or replace the OOS workflow and terminal publication authority.

### Product register pages

For repository registration, use the same authenticated read with
`view=repositories` and one to 25 sorted unique `key` parameters. Each key is
the lowercase SHA-256 hex digest of the UTF-8 workspace identifier including
`repo:`. Do not include private names or credentials in the query. The
`workspace-repository-statuses` reply covers every key, including confirmed
absence. Check its digest and revision. A read failure cannot establish absence.
Only committed evidence is in this reply. The Console checks installation
records independently and requires an active match before use. The service
rechecks authority freshness before reusing a revision's status index.

`GET /v1/projections/workspace-continuity?view=products` uses the same authenticated
read credential. Optional `query`, `maturity` and `posture` select a source-wide
product register page. It returns `workspace-products-page`, a digest-bound
selection, filtered total, authority revision and at most 25 products. Pass
`page.next_cursor` unchanged; a changed source or selection requires first-page
refresh. `id=product:<name>` independently reads the exact original.

The page hydrates only selected readiness. Complete continuity keeps its global
scope and latest-readiness meaning; one actor-scoped batched query replaces the
previous per-product query loop. Historical readiness, foreign actors and stale
approval cannot become current authority through paging. No policy, publication,
identity or mutation authority changes.

### Product Publication Readiness

OOS submits one digest-bound evaluation to
`POST /v1/readiness/product-publication` through the existing authenticated
WGCF caller boundary. The envelope names the exact Workspace Governance
revision, the exact product-source revision described by the owner manifest,
and the later owner-repository revision that commits that manifest. These are
deliberately separate: a manifest cannot contain the hash of the commit that
contains itself.

WGCF reads Product Publication policy and active product inventory only from
committed Workspace Governance truth. It then reads the owner manifest from
the declared committed revision, proves that revision descends from the source
snapshot, matches the submitted canonical digest, belongs to an authorized
runtime or source owner, and is current in the trusted owner history. It also
checks publication action, posture tuple, lifecycle eligibility, expected
version, request time, request identity, and idempotency reuse.

Explicitly configured legacy owner roots retain their existing behavior. The
normal factory may also resolve a typed active source-only owner beneath the
existing fixed Platform `/sources` parent, after native Inventory promotion and
active product registration. It reuses the Inventory authority/schema and
source-owner eligibility rules, exact provider identity and promotion lineage.
The existing Platform attribution marker must be unexpired and bind the clean
regular Git snapshot and canonical head. An Intake entry, a directory's mere
presence, stale/foreign attribution, ignored local residue, symlinks, inactive
owners, provider conflicts or arbitrary paths do not authorize Publication.
The reader never executes app source. Fresh source visibility is not itself
publication, hosting or release acceptance.

Schema-v2 requests also bind the current committed Workspace Inventory history.
WGCF verifies that the manifest's lifecycle event is the latest event for the
same product, that its digest, sequence, action, predecessor, and resulting
record state match committed authority, and that its receipt identity belongs
to the same lifecycle operation. Archive readiness requires the exact retirement
event. Restore readiness additionally requires the exact prior suspension or
retirement event, the exact previous archived publication receipt, and a fixed
`archived` to `unlisted` target. A listed restore target is invalid input.

The result is an immutable `product-publication-readiness` artifact with both
source and manifest revisions, policy and inventory bindings, a bounded
15-minute lifetime, and deterministic `ready`, `stale`, or `blocked` findings.
Schema-v2 readiness also preserves the exact lifecycle binding, history digest,
current publication posture, action, and previous publication receipt for OOS
to verify before any mutation.
Exact retries reuse caller-scoped evidence; conflicting evaluation, request, or
idempotency identities return 409. Readback uses
`GET /v1/readiness/product-publication/{readiness_token}`. Malformed or
untrusted source bindings return 422, oversized requests 413, missing caller
evidence 401/403, absent caller-scoped readback 404, and unavailable authority
or storage 503.

This source capability does not publish, mutate product inventory or history,
write an owner manifest, restore runtime/release/access, issue a Security
decision, or activate runtime. Lifecycle readiness extends the already
commissioned evaluator route; OOS action activation and Platform commissioning
remain separate later Epic 894 gates. Migration
`0015_product_publication` stores immutable evaluation evidence only.

### Prototype Landing Readiness

OOS submits the exact Entry Packet, accepted Landing request, and Landing plan
to `POST /v1/readiness/prototype-landing`. WGCF validates the pinned Workspace
Governance contract and Security review, then compares the artifact chain with
the current committed Prototype Studio registry, record identity, source path,
and source revision.

The response contains the authority-owned `prototype-landing-readiness`
artifact and immutable ledger metadata. A hard policy denial returns
`blocked`; source drift without another denial returns `stale`; only an exact
safe local Landing returns `ready`. Readback is caller-scoped at
`GET /v1/readiness/prototype-landing/{token}`. Readiness expires after 15
minutes and must be refreshed before apply.

WGCF does not write Prototype source, resolve unadmitted external source,
inspect an import without an authoritative receipt, activate runtime, approve
real data, grant external exposure, or claim Security acceptance. The source
capability pins the merged normal-availability review and is active only for
`dev-integration`; the runtime still refuses availability unless Platform sets
`WGCF_PROTOTYPE_LANDING_READINESS_ENABLED=true` in the approved composition.
Migration `0011_prototype_landing` stores evaluation evidence only.

Landing and Maturity both validate the current Studio registry, including
records already advanced by Closure. Their bundled registry schema and declared
source minimum must therefore match the reviewed canonical Studio evolution,
not merely each bundle's historical initialization fixture. Current source
includes `delivery-governed` and explicit source custody. Refresh both affected
copies and pins together; do not disable exact-source/schema checks. Read-only
snapshots against actual committed Studio and native Git regression cases must
pass before claiming the composed readiness path is operational.

### Prototype Maturity Readiness

OOS submits one digest-bound Candidate Promotion or Baseline Promotion request
and its assembled packet to `POST /v1/readiness/prototype-maturity`. WGCF reads
the committed Prototype Studio registry and authority-backed evidence, then
returns exactly eight contract-defined checks with `ready`, `blocked`, or
`stale` outcome. Caller-scoped immutable readback is available at
`GET /v1/readiness/prototype-maturity/{token}` for 15 minutes.

Baseline validates the registry-declared `candidate_record_ref`, including a
bounded `candidate-<12-hex>` record from a reopened cycle. Historical
`candidate.json` is the compatibility default only when the field is absent.
A declared missing, invalid, cross-Prototype or unsafe active record never
falls back to a valid historical Candidate. Record schema, identity, linked
reference and digest checks remain mandatory.

This boundary does not edit Prototype Studio, make the operator decision,
apply a lifecycle transition, or claim Delivery, runtime, publication, or
Security approval. The source capability pins the merged normal-availability
review, composed conformance, and dedicated identity evidence and is active
only for `dev-integration`; the runtime still refuses availability unless
Platform sets `WGCF_PROTOTYPE_MATURITY_READINESS_ENABLED=true` in the approved
composition. Migration `0012_prototype_maturity` stores evaluation evidence
only.

### Prototype Closure Readiness

The source-gated Closure evaluator accepts one digest-bound evaluation at
`POST /v1/readiness/prototype-closure`. Its request must match the pinned
Workspace Governance Closure v2 schema and the current committed Studio
revision and record digest. WGCF checks the action-specific lifecycle, source
custody, Studio history, and owner-backed target evidence. It returns an
immutable `prototype-closure-readiness` artifact with `ready`, `blocked`, or
`stale` outcome. `GET /v1/readiness/prototype-closure/{token}` is scoped to the
original OOS caller; its ledger state becomes `stale` if Studio advances and
`expired` after 15 minutes.
The artifact retains bounded owner, reference, digest, subject, Prototype id,
and source-packet metadata for each evaluated proof, not the receipt body or
credential. For `apply-delivery`, the accepted Baseline and Prototype-to-Delivery
ingress receipts are OOS-issued proof. The ART owns the exact target readback,
not either OOS receipt. WGCF requires the ingress receipt to bind the committed
Studio packet and Prototype id to that exact target before Closure can start.
The existing-item target route remains unsupported.

This route does not accept caller-submitted evidence as owner proof. The
source-level resolver routes each action-specific lookup to a configured
reader for the required owner and fails closed when a reader is absent. Test
readers prove contract behavior, not live authority. The normal runtime remains
disabled by default. A `dev-integration` enable flag only constructs the reader
graph when the committed Studio root, OOS endpoint, caller credential file, and
service identity are configured. The Studio reader verifies the committed
retention plan and exact retained Git objects. The OOS reader carries bounded
owner lookups with its own credential; fields not yet implemented by OOS fail
closed. OOS reconciliation and Platform activation remain separate work.

Native durable-owner lookups carry the accepted Studio packet and the exact
finalized source-work Review Packet acceptance reference. Transfer discovery
uses only that reference; it does not scan work sessions or accept a caller's
proof body. The existing OOS reader retains the eight-field verified-reference
wire shape. Its durable source lookups have a30-second bound; other lookups
retain5 seconds. Graduation receipt
lookups carry the current Studio record's existing `delivery_target_ref` when
the request has no explicit target. The native owner still verifies that exact
target against the immutable receipt, source packet, Prototype and current
owner/version. This avoids scanning unrelated ART records without expanding
the lookup deadline or adding another request field. A retained acknowledged
graduation request keeps its identity and source binding.

The Closure issue handler uses the existing bounded ASGI
thread pool so a single-worker fabric can serve OOS's authenticated native
artifact callback while owner verification is pending. This is not a new
background workflow or evidence engine. Native operator approval, current
readiness, OOS's fresh owner recheck and Studio's reviewed mutation remain
separate gates; source-only conformance does not activate the composition.
`ready` is an evidence assessment, not human approval or permission to mutate
Studio. The request digest binds operator,
correlation, idempotency, action, and source revision; OOS must re-check ledger
state and exact authority before any source mutation. Migration
`0013_prototype_closure` stores evaluation evidence only.
Readback does not detect later target revocation; OOS must resolve target
authority again at the mutation boundary.

### Lifecycle Transition Readiness

OOS submits one current, digest-bound transition projection to
`POST /v1/readiness/lifecycle-transitions`. WGCF accepts only the three admitted
routes: Proposal to Delivery, Proposal to Prototype, and Prototype to Delivery.
It checks route/domain binding, projection freshness, ordered source history,
state-specific evidence, and credential-safe references. The response records
`ready`, `blocked`, `requires-action`, or `terminal` with bounded findings and
owner-routed escalation metadata. Immutable readback is caller-scoped at
`GET /v1/readiness/lifecycle-transitions/{readiness_token}`.

WGCF does not create, advance, return, cancel, or apply a transition. OOS owns
workflow and transition state; source and target domains own their records;
Security owns acceptance; Platform owns runtime activation. The source remains
disabled unless the approved `dev-integration` composition explicitly sets
`WGCF_LIFECYCLE_TRANSITION_READINESS_ENABLED=true`. Migration
`0014_lifecycle_readiness` stores evaluation evidence only.

The default operator output must be compact. Full validation output belongs in
artifacts referenced by receipts and ledger events.

## Required CLI Shape

```bash
wgcf status
wgcf graph query --scope repo:<name> --manifest <path>
wgcf graph query --scope component:<name> --manifest <path>
wgcf graph query --scope art:<delivery-id> --manifest <path>
wgcf sources snapshot --workspace-root <path>
wgcf plan --scope repo:<name>|component:<id>|art:<delivery-id>|changed-file:<path>|workspace --tier smoke|scoped|full|release
wgcf check --scope repo:<name>|component:<id>|art:<delivery-id>|changed-file:<path>|workspace --tier smoke|scoped|full|release
wgcf catalog plan --workspace-root <path> --scope <scope> --profile <profile> --tier smoke|scoped|full|release
wgcf catalog check --workspace-root <path> --scope <scope> --profile <profile> --tier smoke|scoped|full|release [--operator-approved]
wgcf receipts list
wgcf inspect --receipt <receipt-id-or-path>
wgcf metrics receipts
wgcf readiness --target workspace|repo:<name>|component:<name>|operator-surface:<id> --profile <profile>
wgcf agent-action evaluate --request <request.json> --current <current.json> --ledger <ledger.jsonl> --actor <actor>
wgcf lifecycle plan --profile developer|ci|enterprise
wgcf lifecycle apply --profile developer|ci|enterprise --confirm
wgcf art graph --context <broker-context.json>
wgcf art readiness --context <broker-context.json> --operation complete --target-item-id <id>
wgcf art evidence --receipt <receipt.json> --item <id> --changed-surface <summary> --summary <summary>
```

Future CLI shape:

```bash
wgcf run --plan <plan-id-or-file> --emit-receipt
wgcf ledger tail --limit <n>
wgcf explain --decision <decision-id>
```

Required CLI behavior:

- default to compact human-readable summaries
- support `--json` for implemented automation surfaces
- return receipt, artifact, and ledger references for full evidence
- deny or block readiness when authority truth is unknown or stale
- block ART readiness when broker context shows a `Target PI`/`Iteration`
  mismatch, unless the iteration is an explicitly allowed `Program-wide / ...`
  label
- block completion of the last open `User story` or `Defect` child when its
  parent Feature is missing closeout-ready narrative headings
- avoid printing raw validation dumps unless explicitly requested

## Dev-Integration Evidence Storage

The active `governance-control-fabric` dev-integration profile adds one
namespace-local S3-compatible evidence store beside PostgreSQL. It is a local
custody proof, not governed stage or production storage.

Use the shared Platform runner from `platform-engineering`:

```bash
make devint-up PROFILE=governance-control-fabric
make devint-status PROFILE=governance-control-fabric
make devint-smoke PROFILE=governance-control-fabric
make devint-backup PROFILE=governance-control-fabric
make devint-restore PROFILE=governance-control-fabric \
  BACKUP_FILE=<operator-scoped-backup> \
  CONFIRM=restore-wgcf-evidence
make devint-down PROFILE=governance-control-fabric
make devint-reset PROFILE=governance-control-fabric \
  CONFIRM=reset-wgcf-evidence
make devint-promote-check PROFILE=governance-control-fabric
```

`down` preserves PostgreSQL and object-storage PVCs. `backup` records current
objects and exact receipt-bound bytes without credentials, and writes only
under the reset-archived profile backup directory. `restore` validates the
archive and every object against its manifest before mutation. Validation and
restore consume the same kernel-sealed, descriptor-bound archive and manifest,
so path replacement or in-place writes cannot change the accepted bytes during
the transaction. Restore captures a pre-restore backup when the receipt-bound
live version is present, creates new server-assigned object versions, rebinds each
receipt to its new immutable version with an explicit supersession map, and
then proves restored content addresses. The restore receipt identifies its
source as `sha256:<archive-digest>`; verify the retained bundle against that
value using its adjacent manifest's `archive_sha256` or `sha256sum` rather than
relying on the operator-selected path. `reset` is destructive and fails closed
without the exact confirmation above. Before clearing profile state, confirmed
reset validates every backup against its adjacent manifest, then preserves the
complete backup directory in the operator-scoped reset archive with one atomic
rename so the documented restore path remains usable after interruption. If the receipt-bound live version is gone,
restore skips the pre-restore backup only after proving the entire live bucket
has no versions and records that empty-store state in the restore receipt.

Activation also fails closed unless the profile carries the routed
`security-architecture` evidence-custody review and that review exists in the
landed `origin/main` history with the pinned content digest. The `up` action proves the API and
maintenance allow paths and an unselected-Pod denial against the live storage
Service. Storage-affecting lifecycle commands also require the
`workspace-governance` profile entry at the owner profile's pinned commit and
content digest to be landed on `origin/main` and to carry the exact Platform
acceptance, actions, and handoff checks declared by the owner profile. This
keeps a merged owner implementation dormant until landed workspace authority
activates the same contract and the pinned, landed Platform acceptance commit
matches its declared digest. The API receives only the bucket-scoped application
credential; the storage root credential remains limited to the storage and
named maintenance workloads. The root-user and application access-key names are immutable;
rotation changes both secret values together and retains the prior pairs in a
temporary namespace Secret until both revocation probes pass. The `up` action uses that
application identity to prove a same-key
overwrite cannot make the accepted bytes unreachable, restores the accepted
payload as current, and writes a receipt bound to the accepted object version
ID. Shared smoke verifies that pinned version without mutating storage and
proves the application identity cannot delete either the current object or the
receipt-bound object version.
It also recreates and removes bounded network-probe Jobs so each smoke run
proves current CNI enforcement rather than trusting an earlier `up` artifact.
Backup, restore, and smoke fail closed while a credential-retirement Secret
remains pending, so no evidence capture, recovery mutation, or read-only success
can bypass an interrupted rotation's denial proof.

## Temporal Activity Worker

The worker exposes a connection-free diagnostic:

```bash
wgcf-worker status
```

This is not a separate governance workflow command and does not expand the
authority contract. It proves the owner adapter, task queue, activity
registration, and activation posture without contacting Temporal.

The only implemented activity is:

- activity: `wgcf.validation-readiness.evaluate`
- queue: `wgcf.validation-readiness.v1`
- definition: `validation-readiness-run` version `1`
- validation: `component:workspace-governance`, `smoke`,
  `local-read-only`
- readiness target: `repo:workspace-governance-control-fabric`

Failure semantics are split by whether bounded evidence was produced:

- `blocked`: validation or readiness reached a terminal governance decision
- `timed-out`: a bounded validator exhausted its configured command timeout
- `unavailable`: bounded execution proved a required local execution
  capability was unavailable
- `WGCF_CONTRACT_REJECTED` and `WGCF_IDEMPOTENCY_CONFLICT`: non-retryable
  activity failures
- `WGCF_ACTIVITY_TIMED_OUT`, `WGCF_ACTIVITY_UNAVAILABLE`, and
  `WGCF_ACTIVITY_RETRYABLE`: retryable pre-result activity failures
- cancellation: propagated as native Temporal cancellation only after the
  isolated owner process group has stopped or completed

Temporal failure messages are stable and omit raw exception details. OOS owns
retry limits, activity timeouts, and terminal run projection. The activity
adapter heartbeats every two seconds and runs synchronous validation in an
isolated process group with a four-minute spawn-and-execution limit. Owner
evidence remains in an attempt-specific staging root until the complete process
group is confirmed absent; only then does an atomic rename grant canonical
evidence authority. Receipt artifact references are pre-bound to that committed
root, so promotion preserves their custody paths and digests. Cancellation
cannot interrupt the bounded stop-and-confirm task itself. Cancellation,
timeout, or unconfirmed termination leaves the attempt quarantined, so a retry
cannot overlap canonical evidence writes.
Aggregate ordering also requires OOS to schedule the activity with Temporal's
`WAIT_CANCELLATION_COMPLETED` policy, no heartbeat timeout, and a five-minute
start-to-close window that outlives WGCF's four-minute limit, five-second TERM
grace, and five-second group-exit confirmation; WGCF does not own those
settings. Heartbeats exist for cancellation delivery, not as proof that owner
execution stopped. When both sides are present, a cancelled or timed-out OOS
attempt cannot release a retry that shares canonical mutation authority with an
earlier WGCF owner.

Operator Orchestration Service owns the aggregate workflow, run state, retry
policy, and operator projection. WGCF owns only this bounded activity and its
fabric-local receipt, artifact, ledger, and idempotency records. The Temporal
payload contains no local path or raw validator output.

`wgcf-worker run` refuses to connect unless the worker is enabled, activity
execution is explicitly authorized, and a fresh Security activation review
reference is supplied. A successful `status` command is source-readiness
evidence only.

### Controlled commissioning proof

The first-runtime commissioning path is deliberately separate from normal
worker activation:

```bash
wgcf-worker controlled-proof status --repo-root .
```

This command is connection-free. It reports whether the controlled worker
source exists and whether an exact permit-derived owner context would authorize
startup. `wgcf-worker controlled-proof run` is denied unless all of these agree:

- `WGCF_CONTROLLED_PROOF_ENABLED=true`
- `WGCF_CONTROLLED_PROOF_EXECUTION_AUTHORIZED=true`
- raw context file and `WGCF_CONTROLLED_PROOF_CONTEXT_DIGEST`
- source revision baked into the worker image and matching the owner context
- writable durable evidence storage at the default controlled-evidence root or
  `WGCF_CONTROLLED_PROOF_EVIDENCE_ROOT`
- controlled Temporal address, namespace, task queue, and worker identity
- unexpired authorization and commissioning-session bindings in the context

The controlled worker polls only
`wgcf.controlled-proof.validation-readiness.v1`. It accepts only OOS activity
requests whose authorization, session, scenario execution, operator, source,
Temporal metadata, and required WGCF receipt ownership match the mounted
context. Reuse of an idempotency key across a different context or request is a
non-retryable mismatch.

WGCF executes the existing bounded validation/readiness owner path and leaves
its normal compact activity result unchanged. Separately, it records one
reference-only owner receipt under the controlled evidence root. The receipt
binds the permit, approvals, consumption evidence, session, scenario, actual
activity id, and bounded observation/result digests. It is not activation,
promotion, or post-run Security acceptance.

The controlled worker reads source identity only from the root-owned
`/opt/wgcf/build/source-revision` image file; deployment environment cannot
override it. It revalidates its context and image provenance while polling and
before a successful receipt commit. Cancellation is acknowledged only after the
owner process group is confirmed absent. Context revocation, expiry, identity
drift, queue drift, source drift, an unusable evidence root, or unconfirmed
process termination fail closed.

## Dev-Integration API Access

The first operator-access path is the `governance-control-fabric`
dev-integration profile. It deploys local PostgreSQL plus the published WGCF
API image into local k3s, runs database migrations, exposes a ClusterIP
Service, and writes access, health, readiness, database-migration, and smoke
artifacts under `.dev-integration/governance-control-fabric/<operator>`.

```bash
make -C /home/mfshaf7/projects/platform-engineering devint-up PROFILE=governance-control-fabric
make -C /home/mfshaf7/projects/platform-engineering devint-status PROFILE=governance-control-fabric
make -C /home/mfshaf7/projects/platform-engineering devint-smoke PROFILE=governance-control-fabric
make -C /home/mfshaf7/projects/platform-engineering devint-access PROFILE=governance-control-fabric
make -C /home/mfshaf7/projects/platform-engineering devint-down PROFILE=governance-control-fabric
```

This path is intentionally local dev-integration. It is not a stage deployment
and does not create a governed platform PostgreSQL instance. The profile
renders the activity worker at zero replicas until the activation gates above
are satisfied.

## Required API Shape

The API is now available for local dev-integration contract iteration. Do not
deploy it to governed stage or prod until platform and security gates approve
that runtime posture.

Required route meanings:

- `GET /healthz`
- `GET /readyz`
- `GET /v1/status`
- `GET /v1/graph`
- `GET /v1/graph/query?scope=<scope>`
- `GET /v1/budgets`
- `POST /v1/lifecycle/retention-plan`
- `POST /v1/lifecycle/retention-apply`
- `GET /v1/source-snapshots/status`
- `POST /v1/validation-plans`
- `POST /v1/validation-runs`
- `GET /v1/receipts`
- `GET /v1/receipts/{receipt_id}`
- `GET /v1/metrics/receipts`
- `GET /v1/governance-history`
- `GET /v1/governance-history/{history_id}`
- `POST /v1/readiness/evaluate`
- `POST /v1/agent-actions/evaluate`
- `POST /v1/art/graph`
- `POST /v1/art/readiness`
- `POST /v1/art/evidence-packet`
- `POST /v1/artifacts/delivery-art`
- `GET /v1/artifacts/delivery-art/{digest_hex}`
- `GET /v1/artifacts/delivery-art/architecture-packets/latest`
- `POST /v1/artifacts/delivery-art/{digest_hex}/reconcile`
- `POST /v1/readiness/delivery-art`
- `GET /v1/readiness/delivery-art/{receipt_token}`

Future route meanings:

- `POST /v1/source-snapshots`
- `GET /v1/decisions/{decision_id}/explain`

No required route mutates upstream authority stores.

## Governance Operations Console Readiness

The future Governance Operations Console must be built on stable WGCF API
semantics, not private UI-only assumptions.

Readiness criteria live at:

- [../architecture/governance-operations-console-readiness.md](../architecture/governance-operations-console-readiness.md)

The console may read compact status, graph, validation, receipt, readiness,
ledger, and escalation state after those routes are implemented and approved
for deployment. It must not become an authority source, bypass broker-owned ART
mutation, or expose raw artifacts without an approved artifact custody path.

`GET /v1/governance-history` is the normalized list boundary for readiness,
escalation, ledger, and receipt metadata. It uses opaque keyset cursors, a
bounded page size, source-level availability and truncation state, and a
dedicated read-only Console caller credential. Detail readback uses the stable
opaque `history_id`. Neither route returns stored payloads, raw artifacts,
local paths, secrets, or approval authority. Evidence navigation is limited to
allowlisted owner routes, and expired readiness is labeled `stale`.

For the Console timeline, use inclusive UTC `start`, exclusive UTC `end`
and `window=true`. Each returned record has an opaque position. Advance
through consumed positions only. When a page is exhausted follow its
`next_cursor`, including on empty filtered pages. Changing the filters requires
a fresh read. `focused=true` hides routine evidence reads while preserving
failed, blocked, stale and actionable events. `summary=true` defers evidence
routes to `GET /v1/governance-history/{history_id}`.

For full history windows the Console can supply `X-Activity-Contains`, one
necessary lowercase ASCII word or number of 3 to 128 characters. Only the
safe projection is searched. Keep the same keyset query and page size, skip
clear nonmatches before transfer and continue at the last examined key even
when no candidates were returned. The Console applies the full phrase and
display labels. The cursor binds the term. Summary and detail reads omit it.

Migration `0017_history_order` indexes event time and identity on each source.
It adds 16 ordering indexes and one partial index for the focused ledger view.
The focused index omits routine successful reads while preserving denied and
failed operations. Rehearse on an isolated copy at the expected volume before
rollout. Standard index creation can block writers. Check build time, available
space, query plans for both views and a denied event. Downgrading to
`0016_instance_records` removes these indexes. The isolated migration check
does not establish the impact on an active installation.
The read merges bounded key sets before projecting the selected records. A
recent read rechecks keys and source coverage every time and may reuse up to
eight immutable ledger summaries in memory. Detail and mutable readiness
records are evaluated afresh. Check source state before interpreting gaps.
A page bound limits the records projected. Database work still depends on
index selectivity, especially when many recent reads are hidden.

No dashboard implementation is part of the current operator surface.

## Context Governance Gateway Packet Seam

The future Context Governance Gateway is a separate packet producer. WGCF
consumes packet metadata, receipt refs, digests, and readiness signals; it does
not capture raw context or implement the gateway.

Integration seam:

- [../architecture/context-governance-gateway-integration.md](../architecture/context-governance-gateway-integration.md)

Default posture is deny raw model projection. WGCF evidence projections may
carry packet ids, producer receipt refs, digests, policy decisions, and safe
summaries only.

## Records Operators Should Expect

- `source-snapshot`
- `validation-plan`
- `validation-run`
- `control-receipt`
- `art-readiness-receipt`
- `art-evidence-packet`
- `evidence-projection`
- `runtime-governance-record`
- `agent-action-policy-decision`
- `readiness-decision`
- `retention-plan`
- `correlation-id`
- `receipt-metrics`
- `ledger-event`
- `authority-reference`
- `escalation-record`

Use receipts for operator-safe proof. Use ledger events for audit and handoff.
Use upstream PRs, ART records, platform records, and security reviews for their
own authority domains.

Agent-action evaluation is decision-only. The request and current-binding
files must be repo-local for CLI use; API use is restricted to the authenticated
OOS caller scope and binds the current caller to that authenticated identity.
An `allow` decision permits the downstream owner workflow to continue but does
not execute it. `deny` and `review-required` both block downstream execution.
Mutation also requires exact operator approval and a later owner receipt. Raw
context, model output, credentials, and owner-backend results remain outside
the decision and ledger records.

## Governance Manifests

The runtime manifest schema lives at:

- `schemas/governance-manifest.schema.json`

The manifest is an ingestion contract for future graph planning. It declares:

- repos
- components
- validators
- projections
- upstream authority refs

Operators should expect each manifest entity to cite `authority_ref_ids` or
`source_ref_ids`. A manifest that cannot point back to authority refs is not
ready for graph ingestion, because the fabric must not invent policy truth from
local implementation metadata.

The example manifest at `examples/governance-manifest.example.json` is valid
for scaffold testing and demonstrates the compact shape. It is not deployment
approval and not a replacement for workspace-governance contracts.

Current implementation can build an in-memory graph from a valid manifest,
query it through `wgcf graph query` or `GET /v1/graph/query`, build a validation
plan through `wgcf plan` or `POST /v1/validation-plans`, run bounded local
checks through `wgcf check` or `POST /v1/validation-runs`, list compact
receipts through `wgcf receipts list` or `GET /v1/receipts`, inspect one compact
receipt through `wgcf inspect` or `GET /v1/receipts/{receipt_id}`, and evaluate
known local readiness targets through `wgcf readiness` or
`POST /v1/readiness/evaluate`. The graph, plan, receipt, readiness decision,
and ledger records are fabric-local projections only; they do not mutate
authority stores.

Catalog-backed validation is the cutover path for workspace validator
invocation. `wgcf catalog plan` and `wgcf catalog check` consume the
workspace-owned governance validator catalog instead of requiring an operator
to hand-author a repo-local manifest. The catalog remains the authority for
command identity, concrete `wgcf_invocation` commands, representative scopes,
safety class, allowed profiles, and retirement posture. WGCF translates that
catalog into a runtime manifest, emits selected and suppressed catalog entries,
and blocks unresolved placeholders rather than guessing a command family.

Use these representative scopes for #536 shadow parity:

```bash
wgcf catalog check --workspace-root /home/mfshaf7/projects --scope component:workspace-governance --profile local-read-only --tier smoke
wgcf catalog check --workspace-root /home/mfshaf7/projects --scope component:delivery-art --profile dev-integration --tier scoped --operator-approved
wgcf catalog check --workspace-root /home/mfshaf7/projects --scope art:delivery-<id> --profile dev-integration --tier scoped --operator-approved
wgcf catalog check --workspace-root /home/mfshaf7/projects --scope component:platform-runtime --profile dev-integration --tier smoke --operator-approved
wgcf catalog check --workspace-root /home/mfshaf7/projects --scope component:security-review --profile local-read-only --tier smoke
```

`component:delivery-art` proves the broker and component-level health surface.
Use `art:delivery-<id>` when the evidence must include platform-owned scoped
OpenProject ART quality for one concrete initiative.

Direct validators stay available as rollback and source-authority entrypoints
until workspace-governance marks the relevant catalog register
retirement-eligible. Catalog-backed WGCF receipts can become normal operator
evidence only for scopes that pass the platform gate, current security review,
receipt parity, raw-output suppression, and direct-rollback requirements.

Validation planning uses four tiers:

- `smoke`: smallest declared checks for fast local confidence
- `scoped`: checks declared for the requested repo, component, validator,
  projection, authority, ART, or changed-file scope
- `full`: all manifest-declared validators for the current manifest
- `release`: full-surface planning plus current authority-ref freshness
  requirements

Changed-file planning accepts `changed-file:<repo-relative-path>` and expands
it to matching repo and component scopes declared by the manifest. This keeps
file-based planning deterministic without hardcoding validator policy in code.

Manifest validators may declare `reuse_policy.safe_to_reuse`,
`reuse_policy.freshness_seconds`, and
`reuse_policy.invalidate_on_authority_change`. When the planner receives
matching successful receipt records that are still fresh and still match the
validator authority-ref digests, it marks those checks as
`skip_fresh_receipt` candidates in the plan. If authority digests are missing or
changed and invalidation is enabled, the planner selects the validator to run
again and records the cache decision reason in the plan.

Manifest validators may also declare `execution_policy.timeout_seconds`,
`execution_policy.retry_count`, `execution_policy.output_budget_bytes`, and
`execution_policy.fail_on_output_budget_exceeded`. They may also declare
`execution_policy.invocation_class` and `execution_policy.max_duration_ms` so
the operator can see whether a check is intended for inline use, receipt
verification, a hard gate, checkpoint batching, or offline advisory analysis.
These are runtime execution controls only; they do not decide workspace policy.
Receipts record timeout, retry, output-budget, and invocation-budget decisions
as compact metadata while raw stdout/stderr remain in receipt-linked artifacts.

WGCF operation classes are deliberately tiered so the fabric does not become a
synchronous tax on every operator action:

- `inline-fast`: compact context/graph/planning reads such as ART continuation
  and graph query; these must stay bounded and paginated
- `receipt-check`: submit paths verify payload digests and fresh receipts
  instead of recomputing full validation
- `hard-gate`: completion, blocker, risk, and other irreversible mutations can
  fail closed before the owning adapter writes
- `checkpoint-batch`: projection sync, full quality, and broad graph work run
  at evidence checkpoints rather than on every draft mutation
- `offline-advisory`: new or unclassified future operations must be classified
  before becoming synchronous gates

CLI `wgcf budget show` and API `GET /v1/budgets` expose this budget contract.
Graph queries apply the `graph.query` page-size budget and return pagination
metadata with the compact result.

Execution policy also carries the first validator safety controls:
`execution_policy.profile`, `execution_policy.safety_class`,
`execution_policy.allowed_executables`, `execution_policy.allowed_roots`,
`execution_policy.allowed_env_vars`, and `execution_policy.blocked_env_vars`.
WGCF runs validators from a sanitized base environment, blocks secret-like
environment overrides unless explicitly allowlisted, blocks commands outside an
explicit executable allowlist, blocks repo roots outside `allowed_roots`, and
requires explicit operator approval for `network`, `privileged`, or
`host-control` safety classes.

The planner decision can be `planned`, `no_matching_validators`, or `blocked`.
It must explain selected checks, suppressed validators, and any operator-review
reason. Plan records also return `check_statuses` so operator and API surfaces
can distinguish `selected`, `suppressed`, `blocked`, `waived`, `stale`,
`failed`, and `external-owner-required` checks without parsing prose. The core
execution primitive must respect that decision. If the decision is blocked or
requires operator review, it emits a compact receipt without running validators.

Validation execution uses the schemas at:

- `schemas/validation-receipt.schema.json`
- `schemas/ledger-event.schema.json`

Current execution behavior:

- keeps bootstrap validation independent from WGCF receipts: the direct
  `scripts/validate_project.py` scaffold validator remains the bootstrap
  authority, while WGCF-produced receipts are runtime smoke evidence only
- runs only manifest-planned command checks
- runs with `shell=False` from the supplied repo root
- supports simple leading environment assignments such as `PYTHONPATH=...`
- runs with a sanitized base environment and explicit environment allow/block
  controls
- enforces manifest-declared command allowlists, allowed roots, safety classes,
  profiles, invocation classes, and output budgets before invocation
- writes full stdout/stderr to local artifact files for CLI and API callers
- does not publish validation-run command output to the Delivery ART artifact
  store because command output is not an approved registry artifact class
- includes only artifact refs, digests, byte counts, line counts, exit codes,
  duration, planner decision, and outcome in receipts
- includes a compact artifact custody summary in receipts with artifact ids,
  purposes, and a digest manifest, while keeping raw artifact bytes out of
  receipt and ledger records
- records per-check timeout, retry, output-budget, and performance-budget
  decisions in compact receipt metadata
- appends ledger events as JSONL through the core helper
- never embeds raw stdout/stderr in receipts or ART notes

CLI `wgcf check` and API `POST /v1/validation-runs` now compose planning plus
execution into a local receipt and ledger event. CLI `wgcf inspect` and API
`GET /v1/receipts/{receipt_id}` read compact receipt JSON only and refuse paths
outside the configured receipt directory. CLI `wgcf readiness` and API
`POST /v1/readiness/evaluate` evaluate only known targets and supported
profiles, then append a fabric-local ledger event for the readiness decision.
CLI `wgcf run --plan` and API-side database persistence wiring remain later
slices. The Temporal activity adapter exists but stays disabled until runtime
activation is accepted.

The dev-integration profile provisions versioned object storage, an API
workload identity, separate registry caller credentials, and PostgreSQL
metadata for the Delivery ART registry. Its shared seed and lifecycle probes
remain read-only storage proof; an authorized registry write plus a verified
custody receipt is the corresponding operating evidence. The registry may
persist only the artifact classes accepted by the routed Security review;
arbitrary command output remains out of scope.

Policy admission uses the schemas and policies at:

- `schemas/policy-decision.schema.json`
- `policies/opa/admission.rego`
- `policies/opa/validation_blocking.rego`
- `policies/opa/policy_ledger.rego`

Current policy behavior:

- evaluates repo/component admission subjects only
- requires owner repo and upstream authority refs before allow decisions
- blocks stale authority refs
- requires successful validation receipts unless validation is not required or
  a valid waiver is supplied
- records compact `policy.decision.recorded` ledger events linked to receipt
  refs where available
- does not define upstream workspace policy truth, security acceptance, or
  platform deployment approval

Runtime governance records use the schema at:

- `schemas/runtime-governance-record.schema.json`

Current runtime governance record behavior:

- records blocker and impediment decisions with owner, impact, decision path,
  evidence refs, and required next action
- records approval and waiver references with upstream authority refs
- records risk posture without accepting risk locally
- records change evidence links without copying raw runtime evidence into Git
- emits ledger events for runtime records
- always marks the authority boundary as `record-only-not-authority`
- does not mutate ART, OOS approval state, security findings, platform
  deployment state, or workspace-governance contracts

Evidence projection uses the schema at:

- `schemas/evidence-projection.schema.json`

Current projection behavior:

- projects control receipts into compact ART completion evidence fields
- projects control receipts into Review Packet item-evidence references
- projects control receipts into Git/change-record receipt and artifact refs
- includes policy decision ids when supplied by the caller
- never reads or embeds raw artifact content
- does not mutate ART, Review Packets, Git records, or upstream authority stores

## Delivery ART Artifact Registry

The Delivery ART registry is a bounded `dev-integration` custody surface. It
does not author artifacts, decide readiness, or mutate OpenProject. OOS remains
the producer and first semantic validator; WGCF independently verifies the
pinned contract, canonical content, and declared digest before persisting the
bytes through Platform-owned versioned storage. It records append-only metadata
and returns opaque artifact and custody-receipt references.

Approved classes are limited to:

- `delivery_art_architecture_packet`
- `delivery_art_work_start_record`
- `art_review_packet`

Architecture packets may use schema v1 through v6. Versions 1 through 5 are
read-only historical evidence and version 6 is current. Existing immutable
references remain resolvable for already-bound work, but registration of a new
noncurrent packet and a fresh
`architecture-ready` decision are rejected. Version 6 is the only current
authoring shape. It uses the exact per-item start/close execution plan, requires
an executable acyclic schedule, binds each declared gate to one authority work
item, preserves gate evidence prerequisites, and requires machine-readable
runtime capability boundaries and exact evidence ownership. WGCF does not infer
capabilities from historical prose. V6 may declare standard installation
access and no project-specific lifecycle changes. A plan can also record zero
evidence handoffs. Exact work, ordering, boundary, and evidence validation
still applies. A v6 replacement must use
`custody.supersedes` to bind the exact prior durable generation. OOS separately
guards current-pointer cutover by inventorying active sessions.

Readiness treats an Architecture Packet named by `custody.supersedes` as
immutable historical lineage: WGCF proves that the exact content-addressed
object and custody receipt still exist and that its canonical digest is intact,
but applies current semantic validation only to the active packet bound by the
work-start record. This keeps a corrected packet usable without reactivating or
rewriting the invalid predecessor. Review Packet predecessors remain active
finalization dependencies and continue to receive full semantic validation.

WGCF's active v6 support validates that every atomic conformance case names
one existing evidence-owner Landing Unit and that execution ordering followed
by child-to-parent closure reaches every applicable outcome. Readiness selects
v5+ evidence only for the exact Landing Unit matching the Review Packet scope
and the exact requested phase: `merge-ready` before merge or
`operating-ready` after merge. V1-v4 selection behavior remains unchanged, and
v5 remains immutable historical evidence for already-bound work.
The matching OOS and WGCF consumer changes, Security delta review, explicit
version activation, and OOS active-session inventory are recorded. Runtime use
still requires joint dev-integration deployment and live parity verification.

Current v6 validates one exact activation chain for every
`before_runtime_activation` gate. The chain binds exact source repo, revision,
path, field, observed value, and posture, and the evidence revision must equal
that owner's pinned source-snapshot commit. When an owner source change is
required, it also proves a separate source-backed activation Landing Unit
ordered after the human authority and before commissioning. V6 is the only
schema admitted to new custody and fresh architecture readiness.

The API surface is:

- `POST /v1/artifacts/delivery-art` for OOS registration
- `GET /v1/artifacts/delivery-art/{digest_hex}` for OOS or WGCF retrieval
- `GET /v1/artifacts/delivery-art/architecture-packets/latest` for the OOS
  registry writer to resolve the latest custody reference for one exact
  `delivery_id` and `artifact_id`
- `POST /v1/artifacts/delivery-art/{digest_hex}/reconcile` for the WGCF
  reconciler

Callers authenticate with `x-wgcf-caller-id` and
`x-wgcf-caller-secret`. OOS can register and read but cannot reconcile. The
WGCF reconciler can read and reconcile but cannot register. There is no general
operator credential and no delete route.

The architecture lookup verifies the registry lineage and custody receipt.
It returns the requested subject and its opaque URI and digest, or a null
reference for a subject with no stored generations. The lookup returns no
artifact contents or storage details. OOS uses the reference to extend the
registry lineage and checks the active plan separately in OpenProject.

Registration input contains exactly:

```json
{
  "artifact_content": {},
  "content_digest": "sha256:<64-lowercase-hex>"
}
```

`artifact_content` is the source artifact before WGCF-generated digest and
custody fields. WGCF rejects duplicate JSON keys, floating-point values,
numbers outside the safe integer domain, unsupported classes, generated
custody fields, digest mismatch, and content over the bounded request limit.
A changed same-subject artifact must name the exact latest durable artifact in
`custody.supersedes`; retries with the same digest reuse the existing object and
receipt.

The successful response contains the reconstructed durable artifact, immutable
custody receipt, generation, and registry resolution. Public refs are opaque.
Endpoint, bucket, object key, object version, database identity, and secret
material must never appear in the response or ledger. Registration succeeds
before OOS may project references into ART. If later ART projection fails, OOS
retries projection against the existing digest; it must not compensate by
deleting custody evidence.

This implementation does not activate stage or production custody. OOS wiring
and OpenProject safe-reference projection remain outside this owner slice.

## Delivery ART Readiness Receipts

Use artifact-bound readiness only after OOS has authored and semantically
validated the relevant structured packet. This is separate from
`POST /v1/art/readiness`, which checks broker context before an ART mutation.

The issue route is:

- `POST /v1/readiness/delivery-art`

The read route is:

- `GET /v1/readiness/delivery-art/{receipt_token}`

OOS may issue and read receipts. The WGCF reconciler may read receipts but may
not issue them. Both routes use the same method-scoped caller headers as the
artifact registry. Requests identify one readiness level, exact Delivery and
work-item coverage, artifact identity, digest kind, and digest. Architecture,
implementation, and merge readiness resolve an exact durable registry ref.
Operating readiness carries the OOS pre-finalization candidate and a
`readiness-subject` digest; WGCF resolves its durable merge-ready predecessor
and source chain before deciding.

Outcomes are `ready`, `blocked`, or `review_required`. Only `ready` sets
`mutation_allowed` to true. The receipt remains advisory evidence consumed by
OOS: WGCF does not mutate ART, finalize Review Packets, register source
artifacts, approve a release, or accept security risk. Identical evaluation is
idempotent; changed evidence appends a superseding receipt generation. The
routes are source-complete for `dev-integration` only and do not activate stage
or production behavior.

## Database Foundation

The local runtime database stores only fabric-local implementation records:

- governance graph nodes and edges
- source snapshots
- validation plans and runs
- control receipts
- Delivery ART registry entries and custody receipts
- Delivery ART readiness receipts
- readiness decisions
- ledger events
- escalation records

The database does not become the source of truth for workspace contracts,
platform deployment state, security acceptance, or Delivery ART state. Those
remain owned by their upstream repos and systems. The fabric stores digests,
references, receipts, and decisions derived from those authorities.

Source snapshots are digest-only records for upstream authority files, repo
manifests, component contracts, and dev-integration profile files. The current
implementation can build these records in the core library and persist them
with authority digests, freshness markers, graph nodes, graph edges, and
synthetic scope nodes through the fabric-local SQLAlchemy model. CLI and API
wiring for those snapshots remain later slices.

Database configuration uses `WGCF_DATABASE_URL`. Operator status may display a
redacted database URL, but it must not print database passwords or raw
connection secrets.

## Worker Boundary

The worker implements one owner-scoped Temporal adapter. It validates an exact
request schema, rejects extra fields, serializes duplicate keys, returns the
prior result for an identical request, and fails on idempotency-key collisions.
It composes existing validation and readiness primitives rather than defining a
second policy path.

This is build-admitted source, not an active or production worker. The
dev-integration Deployment remains at zero replicas by default and later
activation must prove cross-namespace network policy, payload admission,
restart safety, WGCF cancellation acknowledgement paired with the compatible
OOS wait-for-completion policy, and fresh Security acceptance.

## Profiles

- `local-read-only`
  - local snapshots, validation plans, checks, receipts, and ledger events
- `dev-integration`
  - active local-k3s API and PostgreSQL runtime integration for local contract
    iteration
- `governed-stage`
  - future governed deployment posture after release and security approval

Unknown authority, stale source snapshots, failed shadow parity, missing owner
boundaries, required security deltas, and platform release gates must not pass
best-effort readiness.

## Blockers And Escalation

The fabric emits an escalation record when it cannot continue honestly.

Required blocker triggers:

- `unknown-authority-source`
- `stale-source-snapshot`
- `shadow-parity-failed`
- `missing-owner-boundary`
- `security-delta-required`
- `platform-release-gate-required`

Routing:

- Active ART impact routes through `operator-orchestration-service`.
- Missing workspace authority routes through `workspace-governance`.
- Security deltas route through `security-architecture`.
- Deployment, version, promotion, and runtime adoption gates route through
  `platform-engineering`.

## Denied Behavior

The fabric must not:

- mutate `workspace-governance` contracts directly
- mutate platform approved deployment state
- make security acceptance decisions
- mutate Delivery ART directly
- execute autonomous AI governance decisions
- hide raw validation output only in chat
- replace Review Packets for source-backed ART work
- treat compact output as full evidence

## Day-One Implementation Rule

The first implementation should be local-first and practical, but it must
preserve the workflow shape:

- source snapshot before validation plan
- validation plan before validation run
- receipt before operator success claim
- ledger event for meaningful fabric actions
- escalation record for blockers instead of silent pass/fail ambiguity

If implementation needs a new command, route, record, profile, or authority
meaning, update the `workspace-governance` contract first.


### Product-based publication preparation (staged extension)

`GET /v1/product-publication/preparations/{product_id}` uses the existing
`read-readiness` caller permission to resolve a registered product's typed publication manifest from its trusted source-owner mounts. It
returns only source references, explicit findings, authority revision and a
short expiry; no raw source, credentials, readiness approval or publication
receipt is returned. Source paths cannot be supplied by the caller. Existing
schema, ancestry, provider attribution, source freshness and size checks remain.

OOS composes current publication state and caller-owned recent requests; the
Console reviews that prepared information before using the unchanged submit
path. Missing/ambiguous files are prerequisites, and unavailable sources fail
closed. This read is neither readiness issuance nor authority mutation. The
extension needs exact-source acceptance/commissioning before live claims.
