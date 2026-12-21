from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
import json
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit
from unittest import TestCase
from unittest.mock import patch


REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps/api/src"))
sys.path.insert(0, str(REPO_ROOT / "packages/control_fabric_core/src"))

from control_fabric_core import (
    MAX_AGENT_ACTION_EVALUATION_REQUEST_BYTES,
    MAX_DELIVERY_ART_READINESS_REQUEST_BYTES,
    MAX_LIFECYCLE_TRANSITION_EVALUATION_BYTES,
    MAX_PROTOTYPE_INGRESS_READINESS_REQUEST_BYTES,
    MAX_REPOSITORY_CUSTODY_READINESS_REQUEST_BYTES,
    MAX_REPOSITORY_LIFECYCLE_READINESS_REQUEST_BYTES,
    MAX_REPOSITORY_READINESS_REQUEST_BYTES,
    MAX_REGISTRY_REQUEST_BYTES,
    ArtifactRegistryAuthorizer,
    GovernanceHistoryAuthorizer,
    PACKAGE_VERSION,
)
from control_fabric_core.canonical_json import canonical_digest
from wgcf_api import create_app
from control_fabric_core.workspace_continuity_projection import WorkspaceContinuityProjectionUnavailable


async def asgi_get_json(path: str) -> tuple[int, dict[str, Any]]:
    return await asgi_request_json("GET", path)


async def asgi_post_json(path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    return await asgi_request_json("POST", path, payload)


async def asgi_request_json(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    app: Any | None = None,
    headers: dict[str, str] | None = None,
    raw_body: bytes | None = None,
) -> tuple[int, dict[str, Any]]:
    resolved_app = app or create_app(REPO_ROOT)
    parsed_path = urlsplit(path)
    body = raw_body if raw_body is not None else json.dumps(payload or {}).encode("utf-8")
    messages: list[dict[str, Any]] = []
    request_sent = False

    async def receive() -> dict[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await asyncio.sleep(3600)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        messages.append(message)

    request_headers = {
        "content-type": "application/json",
        "content-length": str(len(body)),
        **(headers or {}),
    }
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "path": parsed_path.path,
        "raw_path": parsed_path.path.encode("ascii"),
        "query_string": parsed_path.query.encode("ascii"),
        "headers": [
            (name.lower().encode("ascii"), value.encode("ascii"))
            for name, value in request_headers.items()
        ],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "scheme": "http",
    }
    await resolved_app(scope, receive, send)
    status = next(message["status"] for message in messages if message["type"] == "http.response.start")
    body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    return status, json.loads(body.decode("utf-8"))


class StubRegistryResult:
    def __init__(self, record: dict[str, Any]) -> None:
        self._record = record

    def to_record(self) -> dict[str, Any]:
        return self._record


class StubArtifactRegistry:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any, str]] = []

    def register(self, raw_request: bytes, *, actor: str) -> StubRegistryResult:
        self.calls.append(("register", raw_request, actor))
        return StubRegistryResult({"registry": {"resolution": "created"}})

    def read(self, content_digest: str, *, actor: str) -> StubRegistryResult:
        self.calls.append(("read", content_digest, actor))
        return StubRegistryResult({"registry": {"resolution": "read"}})

    def read_latest_architecture_reference(
        self, *, delivery_id: str, artifact_id: str, actor: str,
    ) -> dict[str, str] | None:
        self.calls.append(("read-architecture-lineage", (delivery_id, artifact_id), actor))
        return None

    def reconcile(self, content_digest: str, *, actor: str) -> StubRegistryResult:
        self.calls.append(("reconcile", content_digest, actor))
        return StubRegistryResult({"state": "consistent"})


class StubDeliveryArtReadiness:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any, str]] = []

    def issue(self, raw_request: bytes, *, actor: str) -> StubRegistryResult:
        self.calls.append(("issue", raw_request, actor))
        return StubRegistryResult({"receipt": {"resolution": "created"}})

    def read(self, receipt_token: str, *, actor: str) -> StubRegistryResult:
        self.calls.append(("read", receipt_token, actor))
        return StubRegistryResult({"receipt": {"resolution": "read"}})


class StubPrototypeIngressReadiness(StubDeliveryArtReadiness):
    pass


class StubLifecycleTransitionReadiness:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any, str]] = []

    def issue(self, raw_request: bytes, *, actor: str) -> dict[str, Any]:
        self.calls.append(("issue", raw_request, actor))
        return {"readiness": {"outcome": "ready"}, "ledger": {"resolution": "created"}}

    def read(self, token: str, *, actor: str) -> dict[str, Any]:
        self.calls.append(("read", token, actor))
        return {"readiness": {"outcome": "ready"}, "ledger": {"resolution": "read"}}


class StubRepositoryReadiness(StubDeliveryArtReadiness):
    pass


class StubRepositoryCustodyReadiness(StubDeliveryArtReadiness):
    pass


class StubRepositoryLifecycleReadiness(StubDeliveryArtReadiness):
    def impact(self, repository_id: str, action: str):
        return {"repository_id": repository_id, "action": action}



class StubGovernanceHistory:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def list(self, **filters: Any) -> dict[str, Any]:
        self.calls.append(("list", filters))
        return {"projection_state": "complete", "records": []}

    def detail(self, history_id: str) -> dict[str, Any]:
        self.calls.append(("detail", history_id))
        return {"projection_state": "complete", "record": {"history_id": history_id}}


class StubWorkspaceContinuityProjection:
    def __init__(self) -> None:
        self.calls = 0
        self.product_calls = []

    def read(self) -> dict[str, Any]:
        self.calls += 1
        return {
            "projection_state": "current",
            "products": [{"product_id": "product:governance-operations-console"}],
        }

    def read_repositories(self, keys):
        return {"artifact_type": "workspace-repository-statuses", "selection": keys}

    def read_products(self, **selection) -> dict[str, Any]:
        self.product_calls.append(selection)
        return {"artifact_type": "workspace-products-page", "products": [], "page": {"limit": 25, "total": 0, "next_cursor": None}}


class ApiTests(TestCase):
    def registry_app(self) -> tuple[Any, StubArtifactRegistry]:
        registry = StubArtifactRegistry()
        authorizer = ArtifactRegistryAuthorizer(
            oos_secret="o" * 32,
            reconciler_secret="r" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                artifact_registry=registry,
                artifact_registry_authorizer=authorizer,
            ),
            registry,
        )

    def governance_history_app(self) -> tuple[Any, StubGovernanceHistory]:
        history = StubGovernanceHistory()
        authorizer = GovernanceHistoryAuthorizer(
            caller_id="governance-operations-console",
            caller_secret="h" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                governance_history=history,
                governance_history_authorizer=authorizer,
            ),
            history,
        )

    def workspace_continuity_app(
        self,
    ) -> tuple[Any, StubWorkspaceContinuityProjection]:
        projection = StubWorkspaceContinuityProjection()
        authorizer = GovernanceHistoryAuthorizer(
            caller_id="governance-operations-console",
            caller_secret="h" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                workspace_continuity_projection=projection,
                governance_history_authorizer=authorizer,
            ),
            projection,
        )

    def readiness_app(self) -> tuple[Any, StubDeliveryArtReadiness]:
        registry = StubArtifactRegistry()
        readiness = StubDeliveryArtReadiness()
        authorizer = ArtifactRegistryAuthorizer(
            oos_secret="o" * 32,
            reconciler_secret="r" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                artifact_registry=registry,
                artifact_registry_authorizer=authorizer,
                delivery_art_readiness=readiness,
            ),
            readiness,
        )

    def prototype_readiness_app(self) -> tuple[Any, StubPrototypeIngressReadiness]:
        readiness = StubPrototypeIngressReadiness()
        authorizer = ArtifactRegistryAuthorizer(
            oos_secret="o" * 32,
            reconciler_secret="r" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                artifact_registry_authorizer=authorizer,
                prototype_ingress_readiness=readiness,
            ),
            readiness,
        )

    def lifecycle_transition_readiness_app(
        self,
    ) -> tuple[Any, StubLifecycleTransitionReadiness]:
        readiness = StubLifecycleTransitionReadiness()
        authorizer = ArtifactRegistryAuthorizer(
            oos_secret="o" * 32,
            reconciler_secret="r" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                artifact_registry_authorizer=authorizer,
                lifecycle_transition_readiness=readiness,
            ),
            readiness,
        )

    def repository_readiness_app(self) -> tuple[Any, StubRepositoryReadiness]:
        readiness = StubRepositoryReadiness()
        authorizer = ArtifactRegistryAuthorizer(
            oos_secret="o" * 32,
            reconciler_secret="r" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                artifact_registry_authorizer=authorizer,
                repository_readiness=readiness,
            ),
            readiness,
        )

    def repository_custody_readiness_app(
        self,
    ) -> tuple[Any, StubRepositoryCustodyReadiness]:
        readiness = StubRepositoryCustodyReadiness()
        authorizer = ArtifactRegistryAuthorizer(
            oos_secret="o" * 32,
            reconciler_secret="r" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                artifact_registry_authorizer=authorizer,
                repository_custody_readiness=readiness,
            ),
            readiness,
        )

    def repository_lifecycle_readiness_app(
        self,
    ) -> tuple[Any, StubRepositoryLifecycleReadiness]:
        readiness = StubRepositoryLifecycleReadiness()
        authorizer = ArtifactRegistryAuthorizer(
            oos_secret="o" * 32,
            reconciler_secret="r" * 32,
        )
        return (
            create_app(
                REPO_ROOT,
                artifact_registry_authorizer=authorizer,
                repository_lifecycle_readiness=readiness,
            ),
            readiness,
        )

    def agent_action_payload(self) -> dict[str, Any]:
        fixture_root = REPO_ROOT / "contracts/agent-action/fixtures"
        request = json.loads((fixture_root / "request.valid.json").read_text(encoding="utf-8"))
        current = json.loads((fixture_root / "current.valid.json").read_text(encoding="utf-8"))
        now = datetime.now(UTC)
        request["requested_at"] = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        request["expires_at"] = (now + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
        request["integrity"].pop("content_digest")
        request["integrity"]["content_digest"] = canonical_digest(request)
        current["approval_expires_at"] = (now + timedelta(minutes=10)).isoformat().replace(
            "+00:00",
            "Z",
        )
        return {"request": request, "current": current}

    def test_governance_history_list_and_detail_are_authenticated(self) -> None:
        app, history = self.governance_history_app()
        headers = {
            "x-wgcf-caller-id": "governance-operations-console",
            "x-wgcf-caller-secret": "h" * 32,
        }

        list_status, listed = asyncio.run(
            asgi_request_json(
                "GET",
                "/v1/governance-history?category=ledger&limit=7&subject=prototype",
                app=app,
                headers=headers,
            )
        )
        detail_status, detail = asyncio.run(
            asgi_request_json(
                "GET",
                "/v1/governance-history/wgh_record",
                app=app,
                headers=headers,
            )
        )

        self.assertEqual(list_status, 200)
        self.assertEqual(listed["projection_state"], "complete")
        self.assertEqual(detail_status, 200)
        self.assertEqual(detail["record"]["history_id"], "wgh_record")
        self.assertEqual(
            history.calls,
            [
                (
                    "list",
                    {
                        "category": "ledger",
                        "cursor": None,
                        "limit": 7,
                        "outcome": None,
                        "subject": "prototype",
                    },
                ),
                ("detail", "wgh_record"),
            ],
        )

    def test_governance_history_summary_window_forwards_utc_selection(self) -> None:
        app, history = self.governance_history_app()
        headers = {
            "x-wgcf-caller-id": "governance-operations-console",
            "x-wgcf-caller-secret": "h" * 32,
        }
        query = ("?limit=8&window=true&summary=true&focused=true"
                 "&start=2026-12-16T00:00:00Z&end=2026-12-17T00:00:00Z")
        status, _ = asyncio.run(asgi_request_json(
            "GET", "/v1/governance-history" + query, app=app, headers=headers,
        ))
        self.assertEqual(status, 200)
        self.assertEqual(history.calls[0][1], {
            "category": None, "cursor": None, "limit": 8, "outcome": None,
            "subject": None, "window": True, "summary": True, "focused": True,
            "start": "2026-12-16T00:00:00Z", "end": "2026-12-17T00:00:00Z",
        })

    def test_history_narrowing_is_authenticated_and_forwarded(self) -> None:
        app, history = self.governance_history_app()
        headers = {
            "x-wgcf-caller-id": "governance-operations-console",
            "x-wgcf-caller-secret": "h" * 32,
            "x-activity-contains": "alpha",
        }
        status, _ = asyncio.run(asgi_request_json(
            "GET", "/v1/governance-history?window=true", app=app, headers=headers,
        ))
        self.assertEqual(status, 200)
        self.assertEqual(history.calls[0][1]["literal"], "alpha")

    def test_governance_history_rejects_anonymous_access(self) -> None:
        app, history = self.governance_history_app()

        status, body = asyncio.run(
            asgi_request_json("GET", "/v1/governance-history", app=app)
        )

        self.assertEqual(status, 401)
        self.assertEqual(body["detail"], "governance-history caller authentication failed")
        self.assertEqual(history.calls, [])

    def test_workspace_continuity_projection_is_authenticated_and_read_only(self) -> None:
        app, projection = self.workspace_continuity_app()
        headers = {
            "x-wgcf-caller-id": "governance-operations-console",
            "x-wgcf-caller-secret": "h" * 32,
        }

        status, body = asyncio.run(
            asgi_request_json(
                "GET",
                "/v1/projections/workspace-continuity",
                app=app,
                headers=headers,
            )
        )

        self.assertEqual(status, 200)
        self.assertEqual(body["projection_state"], "current")
        self.assertEqual(projection.calls, 1)

    def test_workspace_continuity_projection_rejects_anonymous_access(self) -> None:
        app, projection = self.workspace_continuity_app()

        status, body = asyncio.run(
            asgi_request_json(
                "GET",
                "/v1/projections/workspace-continuity",
                app=app,
            )
        )

        self.assertEqual(status, 401)
        self.assertEqual(body["detail"], "governance-history caller authentication failed")
        self.assertEqual(projection.calls, 0)

    def test_registration_selection_is_authenticated_and_read_only(self) -> None:
        app, projection = self.workspace_continuity_app()
        path = "/v1/projections/workspace-continuity?view=repositories&key=" + "a" * 64
        headers = {"x-wgcf-caller-id": "governance-operations-console", "x-wgcf-caller-secret": "h" * 32}
        self.assertEqual(asyncio.run(asgi_request_json("GET", path, app=app))[0], 401)
        status, body = asyncio.run(asgi_request_json("GET", path, app=app, headers=headers))
        self.assertEqual((status, body["selection"]), (200, ["a" * 64]))
        for suffix in ("&view=products", "&name=raw", "&cursor=next"):
            self.assertEqual(asyncio.run(asgi_request_json("GET", path + suffix, app=app, headers=headers))[0], 400)
        with patch.object(projection, "read_repositories", side_effect=WorkspaceContinuityProjectionUnavailable()):
            self.assertEqual(asyncio.run(asgi_request_json("GET", path, app=app, headers=headers))[0], 503)

    def test_product_register_authentication_selection_and_source_errors(self) -> None:
        app, projection = self.workspace_continuity_app()
        path = "/v1/projections/workspace-continuity?view=products"
        headers = {"x-wgcf-caller-id": "governance-operations-console", "x-wgcf-caller-secret": "h" * 32}
        status, _ = asyncio.run(asgi_request_json("GET", path, app=app))
        self.assertEqual(status, 401)
        self.assertEqual(projection.product_calls, [])
        status, body = asyncio.run(asgi_request_json("GET", path + "&query=console&maturity=owner-managed&posture=active&cursor=abc", app=app, headers=headers))
        self.assertEqual(status, 200)
        self.assertEqual(body["artifact_type"], "workspace-products-page")
        self.assertEqual(projection.product_calls, [{"query": "console", "maturity": "owner-managed", "posture": "active", "cursor": "abc", "product_id": None}])
        for suffix in ("&query=a&query=b", "&limit=100", "&view=products"):
            with self.subTest(suffix=suffix):
                status, _ = asyncio.run(asgi_request_json("GET", path + suffix, app=app, headers=headers))
                self.assertEqual(status, 400)
        self.assertEqual(len(projection.product_calls), 1)
        for error, expected in ((ValueError("invalid cursor"), 400), (LookupError("missing"), 404), (WorkspaceContinuityProjectionUnavailable("invalid metadata"), 503)):
            with self.subTest(expected=expected), patch.object(projection, "read_products", side_effect=error):
                status, _ = asyncio.run(asgi_request_json("GET", path, app=app, headers=headers))
                self.assertEqual(status, expected)
        self.assertEqual(projection.calls, 0)

    def test_agent_action_evaluation_is_authenticated_and_compact(self) -> None:
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            ledger_path = Path(temp_dir) / "ledger.jsonl"
            authorizer = ArtifactRegistryAuthorizer(
                oos_secret="o" * 32,
                reconciler_secret="r" * 32,
            )
            app = create_app(
                REPO_ROOT,
                artifact_registry_authorizer=authorizer,
                agent_action_ledger_path=ledger_path,
            )
            status, payload = asyncio.run(
                asgi_request_json(
                    "POST",
                    "/v1/agent-actions/evaluate",
                    self.agent_action_payload(),
                    app=app,
                    headers={
                        "x-wgcf-caller-id": "operator-orchestration-service",
                        "x-wgcf-caller-secret": "o" * 32,
                    },
                ),
            )

            self.assertEqual(status, 200)
            self.assertEqual(payload["evaluation"]["decision"]["outcome"], "allow")
            self.assertEqual(
                payload["evaluation"]["ledger_event"]["actor"],
                "operator-orchestration-service",
            )
            self.assertTrue(ledger_path.is_file())
            self.assertNotIn("raw_context", json.dumps(payload))

    def test_agent_action_evaluation_rejects_unauthenticated_and_oversized_requests(self) -> None:
        authorizer = ArtifactRegistryAuthorizer(
            oos_secret="o" * 32,
            reconciler_secret="r" * 32,
        )
        app = create_app(REPO_ROOT, artifact_registry_authorizer=authorizer)
        status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/agent-actions/evaluate",
                self.agent_action_payload(),
                app=app,
            ),
        )
        self.assertEqual(status, 401)

        oversized = b"{" + b" " * MAX_AGENT_ACTION_EVALUATION_REQUEST_BYTES + b"}"
        status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/agent-actions/evaluate",
                app=app,
                headers={
                    "x-wgcf-caller-id": "operator-orchestration-service",
                    "x-wgcf-caller-secret": "o" * 32,
                },
                raw_body=oversized,
            ),
        )
        self.assertEqual(status, 413)

    def test_healthz_returns_service_version(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/healthz"))

        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["version"], PACKAGE_VERSION)

    def test_readyz_reports_scaffold_checks(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/readyz"))

        self.assertEqual(status, 200)
        self.assertTrue(payload["ready"])
        self.assertEqual(payload["status"], "ready")
        self.assertIn("pyproject.toml", payload["checks"])

    def test_status_keeps_authority_reference_and_version(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/v1/status"))

        self.assertEqual(status, 200)
        self.assertEqual(payload["version"], PACKAGE_VERSION)
        self.assertEqual(
            payload["authority_contract_ref"],
            "workspace-governance/contracts/governance-control-fabric-operator-surface.yaml",
        )

    def test_graph_returns_manifest_graph_summary(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/v1/graph"))

        self.assertEqual(status, 200)
        self.assertEqual(payload["summary"]["manifest_id"], "wgcf-bootstrap-manifest")
        self.assertGreater(payload["summary"]["node_count"], 0)
        self.assertIn("nodes", payload["graph"])

    def test_graph_query_returns_scope_slice(self) -> None:
        status, payload = asyncio.run(
            asgi_get_json("/v1/graph/query?scope=repo:workspace-governance-control-fabric&limit=1"),
        )

        self.assertEqual(status, 200)
        self.assertEqual(payload["query"]["scope"], "repo:workspace-governance-control-fabric")
        self.assertEqual(payload["query"]["summary"]["node_count"], 1)
        self.assertGreater(payload["query"]["summary"]["node_total_count"], 1)
        self.assertEqual(payload["query"]["budget_decision"]["invocation_class"], "inline-fast")

    def test_budgets_endpoint_exposes_invocation_class_contract(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/v1/budgets?operation=draft.submit"))

        self.assertEqual(status, 200)
        self.assertEqual(payload["profile"], "developer")
        self.assertEqual(payload["budgets"][0]["operation"], "draft.submit")
        self.assertEqual(payload["budgets"][0]["invocation_class"], "receipt-check")
        self.assertEqual(
            payload["evaluation"]["recommended_action"],
            "verify_payload_digest_and_fresh_receipt",
        )

    def test_lifecycle_retention_plan_endpoint_is_dry_run(self) -> None:
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp_path = Path(temp_dir)
            artifact = temp_path / "artifacts/stdout.txt"
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_text("raw output", encoding="utf-8")
            status, payload = asyncio.run(
                asgi_post_json(
                    "/v1/lifecycle/retention-plan",
                    {
                        "artifact_root": str(temp_path / "artifacts"),
                        "ledger": str(temp_path / "ledger.jsonl"),
                        "profile": "ci",
                        "receipt_dir": str(temp_path / "receipts"),
                    },
                ),
            )

            self.assertEqual(status, 200)
            plan = payload["retention_plan"]
            self.assertEqual(plan["profile"], "ci")
            self.assertTrue(plan["requires_confirmation"])
            self.assertTrue(artifact.is_file())

    def test_lifecycle_retention_apply_requires_confirm(self) -> None:
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp_path = Path(temp_dir)
            status, payload = asyncio.run(
                asgi_post_json(
                    "/v1/lifecycle/retention-apply",
                    {
                        "artifact_root": str(temp_path / "artifacts"),
                        "ledger": str(temp_path / "ledger.jsonl"),
                        "receipt_dir": str(temp_path / "receipts"),
                    },
                ),
            )

        self.assertEqual(status, 400)
        self.assertIn("confirmation", payload["detail"])

    def test_graph_rejects_manifest_path_escape(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/v1/graph?manifest_path=../outside.json"))

        self.assertEqual(status, 400)
        self.assertIn("repository root", payload["detail"])

    def test_source_snapshot_status_returns_compact_snapshot(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/v1/source-snapshots/status"))

        self.assertEqual(status, 200)
        snapshot = payload["source_snapshot"]
        self.assertTrue(snapshot["snapshot_id"].startswith("source-snapshot:"))
        self.assertGreater(snapshot["summary"]["authority_ref_count"], 0)
        self.assertIn("workspace-governance-control-fabric", snapshot["repos"])
        self.assertNotIn("digests", snapshot)
        self.assertNotIn("root_path", json.dumps(snapshot, sort_keys=True))

    def test_source_snapshot_status_rejects_workspace_escape(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/v1/source-snapshots/status?workspace_root=/tmp"))

        self.assertEqual(status, 400)
        self.assertIn("workspace", payload["detail"])

    def test_validation_plan_endpoint_returns_compact_plan(self) -> None:
        status, payload = asyncio.run(
            asgi_post_json(
                "/v1/validation-plans",
                {
                    "scope": "repo:workspace-governance-control-fabric",
                    "tier": "smoke",
                },
            ),
        )

        self.assertEqual(status, 200)
        self.assertEqual(payload["plan"]["decision"]["outcome"], "planned")
        self.assertEqual(payload["plan"]["performance_budget"]["invocation_class"], "inline-fast")
        self.assertEqual(payload["plan"]["checks"][0]["validator_id"], "control-fabric-status-smoke")

    def test_receipts_endpoint_lists_empty_receipt_directory(self) -> None:
        status, payload = asyncio.run(asgi_get_json("/v1/receipts?receipt_dir=.wgcf/test-missing-receipts"))

        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 0)
        self.assertEqual(payload["receipts"], [])

    def test_validation_run_and_receipt_detail_endpoints_use_compact_receipts(self) -> None:
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp_path = Path(temp_dir)
            run_status, run_payload = asyncio.run(
                asgi_post_json(
                    "/v1/validation-runs",
                    {
                        "actor": "test-api",
                        "artifact_root": str(temp_path / "artifacts"),
                        "ledger": str(temp_path / "ledger.jsonl"),
                        "receipt_dir": str(temp_path / "receipts"),
                        "scope": "repo:workspace-governance-control-fabric",
                        "tier": "smoke",
                    },
                ),
            )

            self.assertEqual(run_status, 200)
            self.assertEqual(run_payload["receipt"]["outcome"], "success")
            self.assertTrue(run_payload["receipt"]["correlation_id"].startswith("correlation:validation:"))
            self.assertEqual(run_payload["receipt"]["metrics"]["check_count"], 1)
            self.assertFalse(run_payload["receipt"]["suppressed_output_summary"]["raw_output_in_receipt"])
            self.assertTrue(Path(run_payload["receipt_path"]).is_file())
            self.assertTrue((temp_path / "ledger.jsonl").is_file())

            receipt_id = quote(run_payload["receipt"]["receipt_id"], safe=":")
            receipt_dir = quote(str(temp_path / "receipts"), safe="")
            detail_status, detail_payload = asyncio.run(
                asgi_get_json(f"/v1/receipts/{receipt_id}?receipt_dir={receipt_dir}"),
            )

        self.assertEqual(detail_status, 200)
        inspection = detail_payload["inspection"]
        self.assertEqual(inspection["receipt"]["receipt_id"], run_payload["receipt"]["receipt_id"])
        self.assertEqual(inspection["receipt"]["correlation_id"], run_payload["receipt"]["correlation_id"])
        self.assertFalse(inspection["raw_output_embedded"])
        self.assertEqual(inspection["check_status_counts"]["success"], 1)

    def test_metrics_receipts_endpoint_summarizes_compact_receipts(self) -> None:
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp_path = Path(temp_dir)
            run_status, _run_payload = asyncio.run(
                asgi_post_json(
                    "/v1/validation-runs",
                    {
                        "actor": "test-api",
                        "artifact_root": str(temp_path / "artifacts"),
                        "ledger": str(temp_path / "ledger.jsonl"),
                        "receipt_dir": str(temp_path / "receipts"),
                        "scope": "repo:workspace-governance-control-fabric",
                        "tier": "smoke",
                    },
                ),
            )
            receipt_dir = quote(str(temp_path / "receipts"), safe="")
            metrics_status, metrics_payload = asyncio.run(
                asgi_get_json(f"/v1/metrics/receipts?receipt_dir={receipt_dir}"),
            )

        self.assertEqual(run_status, 200)
        self.assertEqual(metrics_status, 200)
        self.assertEqual(metrics_payload["metrics"]["receipt_count"], 1)
        self.assertEqual(metrics_payload["metrics"]["outcome_counts"]["success"], 1)

    def test_readiness_evaluate_endpoint_records_local_ledger_event(self) -> None:
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp_path = Path(temp_dir)
            status, payload = asyncio.run(
                asgi_post_json(
                    "/v1/readiness/evaluate",
                    {
                        "actor": "test-api",
                        "ledger": str(temp_path / "ledger.jsonl"),
                        "profile": "local-read-only",
                        "receipt_dir": str(temp_path / "receipts"),
                        "target": "operator-surface:wgcf-cli",
                    },
                ),
            )

            self.assertEqual(status, 200)
            self.assertTrue((temp_path / "ledger.jsonl").is_file())

        readiness = payload["readiness"]
        self.assertTrue(readiness["ready"])
        self.assertTrue(readiness["correlation_id"].startswith("correlation:readiness:"))
        self.assertTrue(readiness["metrics"]["ready"])
        self.assertEqual(readiness["ledger_event"]["action"], "readiness.decision.recorded")
        self.assertEqual(readiness["mutation_boundary"], "fabric-local decision record only")

    def test_readiness_evaluate_endpoint_blocks_unknown_targets(self) -> None:
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            root = Path(temp_dir)
            ledger = root / "ledger.jsonl"
            status, payload = asyncio.run(
                asgi_post_json(
                    "/v1/readiness/evaluate",
                    {
                        "ledger": str(ledger),
                        "profile": "local-read-only",
                        "receipt_dir": str(root / "receipts"),
                        "target": "repo:not-a-governed-repo",
                    },
                ),
            )
            self.assertEqual(status, 200)
            event = json.loads(ledger.read_text(encoding="utf-8"))
            self.assertEqual(event["target"], "repo:not-a-governed-repo")
            self.assertEqual(event["outcome"], "blocked")

        readiness = payload["readiness"]
        self.assertFalse(readiness["ready"])
        self.assertEqual(readiness["outcome"], "blocked")
        self.assertIn("unknown repo target: not-a-governed-repo", readiness["reasons"])

    def test_art_readiness_endpoint_returns_blocking_projection_recommendation(self) -> None:
        status, payload = asyncio.run(
            asgi_post_json(
                "/v1/art/readiness",
                {
                    "context": {
                        "continuation_context": {
                            "summary": {"open_child_count": 1},
                            "target_item": {
                                "id": 517,
                                "type": "Feature",
                                "status": "ready",
                                "owner_repo": "workspace-governance-control-fabric",
                                "delivery_team": "Platform Architecture",
                                "iteration": "PI-2026-03 / Iteration 1",
                                "target_pi": "PI-2026-03",
                                "descriptionPresent": True,
                                "descriptionHeadings": [
                                    "What This Enables",
                                    "Benefit Hypothesis",
                                    "Scope Boundaries",
                                    "Evidence Expectation",
                                    "Execution Context",
                                    "Operator work notes",
                                ],
                            },
                        },
                        "projection_state": {"dirty": True},
                    },
                    "operation": "complete",
                    "target_item_id": 517,
                },
            ),
        )

        self.assertEqual(status, 200)
        readiness = payload["readiness"]
        self.assertFalse(readiness["mutation_allowed"])
        self.assertTrue(readiness["correlation_id"].startswith("correlation:art-readiness:"))
        self.assertFalse(readiness["metrics"]["mutation_allowed"])
        self.assertTrue(readiness["projection_sync_recommended"])
        self.assertEqual(readiness["recommendations"][0]["action"], "projection_sync")

    def test_art_evidence_packet_endpoint_returns_broker_safe_payload(self) -> None:
        status, payload = asyncio.run(
            asgi_post_json(
                "/v1/art/evidence-packet",
                {
                    "changed_surfaces": ["`surface`: changed."],
                    "completion_summary": "Completed source-backed work.",
                    "item_ids": [517],
                    "receipts": [
                        {
                            "captured_at": "2026-05-01T00:00:00Z",
                            "check_results": [
                                {
                                    "check_id": "unit",
                                    "exit_code": 0,
                                    "status": "success",
                                    "validator_id": "tests",
                                },
                            ],
                            "digest": "sha256:" + "a" * 64,
                            "outcome": "success",
                            "receipt_id": "control-receipt:aaaaaaaaaaaaaaaaaaaaaaaa",
                            "target_scope": "repo:workspace-governance-control-fabric",
                        },
                    ],
                },
            ),
        )

        self.assertEqual(status, 200)
        packet = payload["evidence_packet"]
        self.assertFalse(packet["raw_artifacts_embedded"])
        self.assertIn("- PASS:", packet["completion_payload"]["test_result_evidence"])

    def test_artifact_registry_routes_enforce_caller_scopes(self) -> None:
        app, registry = self.registry_app()
        oos_headers = {
            "x-wgcf-caller-id": "operator-orchestration-service",
            "x-wgcf-caller-secret": "o" * 32,
        }
        wgcf_headers = {
            "x-wgcf-caller-id": "workspace-governance-control-fabric",
            "x-wgcf-caller-secret": "r" * 32,
        }
        digest_hex = "a" * 64

        register_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/artifacts/delivery-art",
                {"request": "bounded"},
                app=app,
                headers=oos_headers,
            ),
        )
        read_status, _ = asyncio.run(
            asgi_request_json(
                "GET",
                f"/v1/artifacts/delivery-art/{digest_hex}",
                app=app,
                headers=oos_headers,
            ),
        )
        denied_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                f"/v1/artifacts/delivery-art/{digest_hex}/reconcile",
                app=app,
                headers=oos_headers,
            ),
        )
        reconcile_status, payload = asyncio.run(
            asgi_request_json(
                "POST",
                f"/v1/artifacts/delivery-art/{digest_hex}/reconcile",
                app=app,
                headers=wgcf_headers,
            ),
        )

        self.assertEqual(register_status, 200)
        self.assertEqual(read_status, 200)
        self.assertEqual(denied_status, 403)
        self.assertEqual(reconcile_status, 200)
        self.assertEqual(payload["reconciliation"]["state"], "consistent")
        self.assertEqual(
            [(operation, actor) for operation, _, actor in registry.calls],
            [
                ("register", "operator-orchestration-service"),
                ("read", "operator-orchestration-service"),
                ("reconcile", "workspace-governance-control-fabric"),
            ],
        )
        self.assertEqual(registry.calls[1][1], f"sha256:{digest_hex}")

    def test_architecture_lineage_is_scoped_to_the_registry_writer_and_exact_subject(self) -> None:
        app, registry = self.registry_app()
        path = "/v1/artifacts/delivery-art/architecture-packets/latest"
        subject = "?delivery_id=delivery-810&artifact_id=architecture-packet%3Adelivery-810-v1"
        oos = {"x-wgcf-caller-id": "operator-orchestration-service", "x-wgcf-caller-secret": "o" * 32}
        reconciler = {"x-wgcf-caller-id": "workspace-governance-control-fabric", "x-wgcf-caller-secret": "r" * 32}

        self.assertEqual(asyncio.run(asgi_request_json("GET", path + subject, app=app))[0], 401)
        self.assertEqual(asyncio.run(asgi_request_json("GET", path + subject, app=app, headers=reconciler))[0], 403)
        self.assertEqual(
            asyncio.run(asgi_request_json("GET", path + subject + "&delivery_id=delivery-811", app=app, headers=oos))[0],
            400,
        )
        self.assertEqual(
            asyncio.run(asgi_request_json("GET", path + subject, app=app, headers=oos)),
            (200, {"delivery_id": "delivery-810", "artifact_id": "architecture-packet:delivery-810-v1", "artifact_ref": None}),
        )
        self.assertEqual(registry.calls, [
            ("read-architecture-lineage", ("delivery-810", "architecture-packet:delivery-810-v1"), "operator-orchestration-service"),
        ])

    def test_artifact_registry_rejects_missing_auth_and_oversized_body(self) -> None:
        app, registry = self.registry_app()
        missing_status, _ = asyncio.run(
            asgi_request_json("POST", "/v1/artifacts/delivery-art", {}, app=app),
        )
        oversized_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/artifacts/delivery-art",
                app=app,
                headers={
                    "x-wgcf-caller-id": "operator-orchestration-service",
                    "x-wgcf-caller-secret": "o" * 32,
                },
                raw_body=b"x" * (MAX_REGISTRY_REQUEST_BYTES + 1),
            ),
        )
        negative_length_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/artifacts/delivery-art",
                app=app,
                headers={
                    "content-length": "-1",
                    "x-wgcf-caller-id": "operator-orchestration-service",
                    "x-wgcf-caller-secret": "o" * 32,
                },
            ),
        )

        self.assertEqual(missing_status, 401)
        self.assertEqual(oversized_status, 413)
        self.assertEqual(negative_length_status, 400)
        self.assertEqual(registry.calls, [])

    def test_artifact_registry_fails_closed_when_runtime_pair_is_incomplete(self) -> None:
        app = create_app(REPO_ROOT, artifact_registry=StubArtifactRegistry())

        status, payload = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/artifacts/delivery-art",
                {},
                app=app,
                headers={
                    "x-wgcf-caller-id": "operator-orchestration-service",
                    "x-wgcf-caller-secret": "o" * 32,
                },
            ),
        )

        self.assertEqual(status, 503)
        self.assertEqual(payload["detail"], "artifact registry is unavailable")

    def test_delivery_art_readiness_routes_enforce_caller_scopes(self) -> None:
        app, readiness = self.readiness_app()
        oos_headers = {
            "x-wgcf-caller-id": "operator-orchestration-service",
            "x-wgcf-caller-secret": "o" * 32,
        }
        reconciler_headers = {
            "x-wgcf-caller-id": "workspace-governance-control-fabric",
            "x-wgcf-caller-secret": "r" * 32,
        }
        token = "a" * 24

        issue_status, issue_payload = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/delivery-art",
                {"request": "bounded"},
                app=app,
                headers=oos_headers,
            ),
        )
        denied_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/delivery-art",
                {"request": "bounded"},
                app=app,
                headers=reconciler_headers,
            ),
        )
        read_status, read_payload = asyncio.run(
            asgi_request_json(
                "GET",
                f"/v1/readiness/delivery-art/{token}",
                app=app,
                headers=reconciler_headers,
            ),
        )

        self.assertEqual(issue_status, 200)
        self.assertEqual(issue_payload["receipt"]["resolution"], "created")
        self.assertEqual(denied_status, 403)
        self.assertEqual(read_status, 200)
        self.assertEqual(read_payload["receipt"]["resolution"], "read")
        self.assertEqual(
            [(operation, actor) for operation, _, actor in readiness.calls],
            [
                ("issue", "operator-orchestration-service"),
                ("read", "workspace-governance-control-fabric"),
            ],
        )

    def test_delivery_art_readiness_rejects_missing_auth_and_oversized_body(self) -> None:
        app, readiness = self.readiness_app()
        missing_status, _ = asyncio.run(
            asgi_request_json("POST", "/v1/readiness/delivery-art", {}, app=app),
        )
        oversized_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/delivery-art",
                app=app,
                headers={
                    "x-wgcf-caller-id": "operator-orchestration-service",
                    "x-wgcf-caller-secret": "o" * 32,
                },
                raw_body=b"x" * (MAX_DELIVERY_ART_READINESS_REQUEST_BYTES + 1),
            ),
        )

        self.assertEqual(missing_status, 401)
        self.assertEqual(oversized_status, 413)
        self.assertEqual(readiness.calls, [])

    def test_prototype_ingress_readiness_routes_are_authenticated_and_bounded(self) -> None:
        app, readiness = self.prototype_readiness_app()
        oos_headers = {
            "x-wgcf-caller-id": "operator-orchestration-service",
            "x-wgcf-caller-secret": "o" * 32,
        }
        reconciler_headers = {
            "x-wgcf-caller-id": "workspace-governance-control-fabric",
            "x-wgcf-caller-secret": "r" * 32,
        }
        token = "b" * 24

        issue_status, issue_payload = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/prototype-ingress",
                {"request": "bounded"},
                app=app,
                headers=oos_headers,
            ),
        )
        denied_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/prototype-ingress",
                {"request": "bounded"},
                app=app,
                headers=reconciler_headers,
            ),
        )
        read_status, read_payload = asyncio.run(
            asgi_request_json(
                "GET",
                f"/v1/readiness/prototype-ingress/{token}",
                app=app,
                headers=reconciler_headers,
            ),
        )
        oversized_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/prototype-ingress",
                app=app,
                headers=oos_headers,
                raw_body=b"x" * (MAX_PROTOTYPE_INGRESS_READINESS_REQUEST_BYTES + 1),
            ),
        )

        self.assertEqual(200, issue_status)
        self.assertEqual("created", issue_payload["receipt"]["resolution"])
        self.assertEqual(403, denied_status)
        self.assertEqual(200, read_status)
        self.assertEqual("read", read_payload["receipt"]["resolution"])
        self.assertEqual(413, oversized_status)
        self.assertEqual(
            [
                ("issue", "operator-orchestration-service"),
                ("read", "workspace-governance-control-fabric"),
            ],
            [(operation, actor) for operation, _, actor in readiness.calls],
        )

    def test_lifecycle_transition_readiness_routes_are_authenticated_and_bounded(self) -> None:
        app, readiness = self.lifecycle_transition_readiness_app()
        oos_headers = {
            "x-wgcf-caller-id": "operator-orchestration-service",
            "x-wgcf-caller-secret": "o" * 32,
        }
        reconciler_headers = {
            "x-wgcf-caller-id": "workspace-governance-control-fabric",
            "x-wgcf-caller-secret": "r" * 32,
        }
        token = "c" * 64

        issue_status, issue_payload = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/lifecycle-transitions",
                {"request": "bounded"},
                app=app,
                headers=oos_headers,
            )
        )
        denied_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/lifecycle-transitions",
                {"request": "bounded"},
                app=app,
                headers=reconciler_headers,
            )
        )
        read_status, read_payload = asyncio.run(
            asgi_request_json(
                "GET",
                f"/v1/readiness/lifecycle-transitions/{token}",
                app=app,
                headers=reconciler_headers,
            )
        )
        oversized_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/lifecycle-transitions",
                app=app,
                headers=oos_headers,
                raw_body=b"x" * (MAX_LIFECYCLE_TRANSITION_EVALUATION_BYTES + 1),
            )
        )

        self.assertEqual(200, issue_status)
        self.assertEqual("created", issue_payload["ledger"]["resolution"])
        self.assertEqual(403, denied_status)
        self.assertEqual(200, read_status)
        self.assertEqual("read", read_payload["ledger"]["resolution"])
        self.assertEqual(413, oversized_status)
        self.assertEqual(
            [
                ("issue", "operator-orchestration-service"),
                ("read", "workspace-governance-control-fabric"),
            ],
            [(operation, actor) for operation, _, actor in readiness.calls],
        )

    def test_prototype_ingress_readiness_fails_closed_without_caller_auth(self) -> None:
        app = create_app(
            REPO_ROOT,
            prototype_ingress_readiness=StubPrototypeIngressReadiness(),
        )

        status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/prototype-ingress",
                {"request": "bounded"},
                app=app,
            ),
        )

        self.assertEqual(503, status)

    def test_repository_readiness_routes_are_authenticated_and_bounded(self) -> None:
        app, readiness = self.repository_readiness_app()
        oos_headers = {
            "x-wgcf-caller-id": "operator-orchestration-service",
            "x-wgcf-caller-secret": "o" * 32,
        }
        reconciler_headers = {
            "x-wgcf-caller-id": "workspace-governance-control-fabric",
            "x-wgcf-caller-secret": "r" * 32,
        }
        console_headers = {
            "x-wgcf-caller-id": "governance-operations-console",
            "x-wgcf-caller-secret": "c" * 32,
        }
        token = "c" * 24

        issue_status, issue_payload = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repositories",
                {"request": "bounded"},
                app=app,
                headers=oos_headers,
            ),
        )
        denied_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repositories",
                {"request": "bounded"},
                app=app,
                headers=reconciler_headers,
            ),
        )
        console_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repositories",
                {"request": "bounded"},
                app=app,
                headers=console_headers,
            ),
        )
        read_status, read_payload = asyncio.run(
            asgi_request_json(
                "GET",
                f"/v1/readiness/repositories/{token}",
                app=app,
                headers=reconciler_headers,
            ),
        )
        oversized_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repositories",
                app=app,
                headers=oos_headers,
                raw_body=b"x" * (MAX_REPOSITORY_READINESS_REQUEST_BYTES + 1),
            ),
        )

        self.assertEqual(200, issue_status)
        self.assertEqual("created", issue_payload["receipt"]["resolution"])
        self.assertEqual(403, denied_status)
        self.assertEqual(401, console_status)
        self.assertEqual(200, read_status)
        self.assertEqual("read", read_payload["receipt"]["resolution"])
        self.assertEqual(413, oversized_status)
        self.assertEqual(
            [
                ("issue", "operator-orchestration-service"),
                ("read", "workspace-governance-control-fabric"),
            ],
            [(operation, actor) for operation, _, actor in readiness.calls],
        )

    def test_repository_custody_readiness_routes_are_authenticated_and_bounded(self) -> None:
        app, readiness = self.repository_custody_readiness_app()
        oos_headers = {
            "x-wgcf-caller-id": "operator-orchestration-service",
            "x-wgcf-caller-secret": "o" * 32,
        }
        reconciler_headers = {
            "x-wgcf-caller-id": "workspace-governance-control-fabric",
            "x-wgcf-caller-secret": "r" * 32,
        }
        token = "d" * 24

        issue_status, issue_payload = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repository-custody",
                {"request": "bounded"},
                app=app,
                headers=oos_headers,
            ),
        )
        denied_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repository-custody",
                {"request": "bounded"},
                app=app,
                headers=reconciler_headers,
            ),
        )
        read_status, read_payload = asyncio.run(
            asgi_request_json(
                "GET",
                f"/v1/readiness/repository-custody/{token}",
                app=app,
                headers=reconciler_headers,
            ),
        )
        oversized_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repository-custody",
                app=app,
                headers=oos_headers,
                raw_body=b"x" * (MAX_REPOSITORY_CUSTODY_READINESS_REQUEST_BYTES + 1),
            ),
        )

        self.assertEqual(200, issue_status)
        self.assertEqual("created", issue_payload["receipt"]["resolution"])
        self.assertEqual(403, denied_status)
        self.assertEqual(200, read_status)
        self.assertEqual("read", read_payload["receipt"]["resolution"])
        self.assertEqual(413, oversized_status)
        self.assertEqual(
            [
                ("issue", "operator-orchestration-service"),
                ("read", "workspace-governance-control-fabric"),
            ],
            [(operation, actor) for operation, _, actor in readiness.calls],
        )

    def test_repository_lifecycle_readiness_routes_are_authenticated_and_bounded(self) -> None:
        app, readiness = self.repository_lifecycle_readiness_app()
        oos_headers = {
            "x-wgcf-caller-id": "operator-orchestration-service",
            "x-wgcf-caller-secret": "o" * 32,
        }
        reconciler_headers = {
            "x-wgcf-caller-id": "workspace-governance-control-fabric",
            "x-wgcf-caller-secret": "r" * 32,
        }
        path = "/v1/readiness/repository-lifecycle/impact/77/archive-provider"
        self.assertEqual(
            (200, {"repository_id": "77", "action": "archive-provider"}),
            asyncio.run(asgi_request_json("GET", path, app=app, headers=oos_headers)),
        )
        self.assertEqual(403, asyncio.run(
            asgi_request_json("GET", path, app=app, headers=reconciler_headers)
        )[0])
        token = "e" * 24

        issue_status, issue_payload = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repository-lifecycle",
                {"request": "bounded"},
                app=app,
                headers=oos_headers,
            ),
        )
        denied_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repository-lifecycle",
                {"request": "bounded"},
                app=app,
                headers=reconciler_headers,
            ),
        )
        read_status, read_payload = asyncio.run(
            asgi_request_json(
                "GET",
                f"/v1/readiness/repository-lifecycle/{token}",
                app=app,
                headers=reconciler_headers,
            ),
        )
        oversized_status, _ = asyncio.run(
            asgi_request_json(
                "POST",
                "/v1/readiness/repository-lifecycle",
                app=app,
                headers=oos_headers,
                raw_body=b"x" * (MAX_REPOSITORY_LIFECYCLE_READINESS_REQUEST_BYTES + 1),
            ),
        )

        self.assertEqual(200, issue_status)
        self.assertEqual("created", issue_payload["receipt"]["resolution"])
        self.assertEqual(403, denied_status)
        self.assertEqual(200, read_status)
        self.assertEqual("read", read_payload["receipt"]["resolution"])
        self.assertEqual(413, oversized_status)
        self.assertEqual(
            [
                ("issue", "operator-orchestration-service"),
                ("read", "workspace-governance-control-fabric"),
            ],
            [(operation, actor) for operation, _, actor in readiness.calls],
        )
