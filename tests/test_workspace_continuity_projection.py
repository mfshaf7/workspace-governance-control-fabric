from __future__ import annotations

import copy
import hashlib
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages/control_fabric_core/src"))

from control_fabric_core.db.models import (  # noqa: E402
    ProductPublicationReadinessRecord,
    metadata,
)
from control_fabric_core.workspace_continuity_projection import (  # noqa: E402
    WorkspaceContinuityProjectionService,
    WorkspaceContinuityProjectionUnavailable,
)
from control_fabric_core.workspace_inventory_contracts import (  # noqa: E402
    InventorySnapshot,
    digest,
)


NOW = datetime(2026, 10, 15, 1, 0, tzinfo=timezone.utc)
REVISION = "a" * 40


class StubAuthority:
    def __init__(self, snapshot: InventorySnapshot) -> None:
        self.value = snapshot

    def current_revision(self) -> str:
        return self.value.revision

    def snapshot(self) -> InventorySnapshot:
        return copy.deepcopy(self.value)


class WorkspaceContinuityProjectionTests(TestCase):
    def setUp(self) -> None:
        engine = create_engine("sqlite://")
        metadata.create_all(engine)
        self.sessions = sessionmaker(bind=engine, expire_on_commit=False)
        self.snapshot = _snapshot()
        self.service = WorkspaceContinuityProjectionService(
            session_factory=self.sessions,
            authority=StubAuthority(self.snapshot),
            clock=lambda: NOW,
        )

    def test_scoped_repository_status_does_not_load_readiness(self) -> None:
        from unittest.mock import patch
        from control_fabric_core.workspace_inventory_contracts import InventoryUnavailable
        authority = self.service.authority
        inventory = self.snapshot.records["repos"]
        active = copy.deepcopy(self.snapshot.records["products"]["products"]["console"])
        active["record"]["id"] = "repo:existing"
        active["record"]["lineage"].update(source="legacy-migration", intake_entry_version=None)
        inventory["repos"]["existing"] = active
        review = copy.deepcopy(self.snapshot.records["intake-register"]["components"]["temporal"])
        review["record"]["id"] = "repo:example"
        review["status"] = "admitted"
        self.snapshot.records["intake-register"]["repos"]["example"] = review
        keys = {name: hashlib.sha256(f"repo:{name}".encode()).hexdigest() for name in ["existing", "example", "unknown"]}
        selection = sorted(keys.values())
        with patch.object(self.service, "_publication_readiness", side_effect=AssertionError), patch.object(
                authority, "snapshot", wraps=authority.snapshot) as read:
            body = self.service.read_repositories(selection)
            self.assertEqual(body.pop("projection_digest"), digest(body))
            self.assertEqual(body["selection"], selection)
            records = {row["key"]: row for row in body["records"]}
            self.assertEqual(records[keys["unknown"]], {"phase": "absent", "key": keys["unknown"]})
            self.assertEqual(records[keys["example"]]["phase"], "intake")
            self.assertEqual(records[keys["existing"]]["status"], "active")
            records[keys["existing"]]["status"] = "retired"
            self.assertEqual(self.service.read_repositories([keys["existing"]])["records"][0]["status"], "active")
            self.assertEqual(read.call_count, 1)
            with patch.object(authority, "current_revision", side_effect=InventoryUnavailable()):
                with self.assertRaises(WorkspaceContinuityProjectionUnavailable):
                    self.service.read_repositories(selection)
            authority.value = InventorySnapshot("b" * 40, self.snapshot.records, self.snapshot.file_digests)
            active["posture"] = "suspended"
            self.assertEqual(self.service.read_repositories([keys["existing"]])["records"][0]["status"], "suspended")
            self.assertEqual(read.call_count, 2)
        for invalid in ([], ["owner"], [selection[0]] * 2, selection[::-1], [f"{i:064x}" for i in range(26)]):
            with self.assertRaises(ValueError):
                self.service.read_repositories(invalid)
        authority.value = InventorySnapshot("c" * 40, self.snapshot.records, self.snapshot.file_digests)
        review["record"]["id"] = "repo:existing"
        with self.assertRaises(WorkspaceContinuityProjectionUnavailable):
            self.service.read_repositories(selection)

    def test_case_1294_positive_projects_one_canonical_identity_across_sources(self) -> None:
        self._store_readiness(expires_at=NOW + timedelta(minutes=5))

        result = self.service.read()

        self.assertEqual(result["projection_state"], "current")
        self.assertEqual(result["authority"]["revision"], REVISION)
        product = result["products"][0]
        self.assertEqual(product["product_id"], "product:console")
        self.assertEqual(product["latest_lifecycle_event"]["action"], "restore")
        self.assertEqual(product["publication_readiness"]["control_state"], "current")
        self.assertTrue(product["publication_readiness"]["actionable"])
        self.assertEqual(result["intake"][0]["record_id"], "component:temporal")
        self.assertEqual(result["authority_boundary"]["mutation_authority"], "none")

    def test_case_1294_negative_stale_readiness_is_visible_but_not_actionable(self) -> None:
        self._store_readiness(
            expires_at=NOW - timedelta(seconds=1),
            authority_revision="b" * 40,
        )

        publication = self.service.read()["products"][0]["publication_readiness"]

        self.assertEqual(publication["control_state"], "stale")
        self.assertFalse(publication["actionable"])
        self.assertEqual(
            publication["stale_reasons"],
            ["expired", "authority-revision-changed"],
        )

    def test_case_1294_negative_non_workflow_caller_readiness_is_not_authoritative(self) -> None:
        self._store_readiness(
            expires_at=NOW + timedelta(minutes=5),
            actor="untrusted-reader",
        )

        publication = self.service.read()["products"][0]["publication_readiness"]

        self.assertEqual(publication["control_state"], "unavailable")
        self.assertFalse(publication["actionable"])

    def test_case_1294_negative_invalid_lineage_fails_closed(self) -> None:
        product = self.snapshot.records["products"]["products"]["console"]
        product["record"]["lineage"]["source"] = "workspace-intake"
        product["record"]["lineage"]["intake_entry_version"] = None

        with self.assertRaises(WorkspaceContinuityProjectionUnavailable):
            self.service.read()

    def test_case_1294_negative_active_and_intake_identity_collision_fails_closed(self) -> None:
        candidate = copy.deepcopy(
            self.snapshot.records["intake-register"]["components"]["temporal"],
        )
        candidate["record"]["id"] = "product:console"
        self.snapshot.records["intake-register"]["products"]["console"] = candidate

        with self.assertRaises(WorkspaceContinuityProjectionUnavailable):
            self.service.read()

    def test_case_1294_negative_history_must_match_current_registry_state(self) -> None:
        self.snapshot.records["workspace-inventory-history"]["events"][0]["after"][
            "record_version"
        ] = 99

        with self.assertRaises(WorkspaceContinuityProjectionUnavailable):
            self.service.read()

    def test_packaged_runtime_uses_explicit_continuity_schema_path(self) -> None:
        source = REPO_ROOT / "schemas/workspace-continuity-projection.schema.json"
        with TemporaryDirectory() as directory:
            packaged = Path(directory) / "workspace-continuity-projection.schema.json"
            packaged.write_bytes(source.read_bytes())
            with patch.dict(
                os.environ,
                {"WGCF_WORKSPACE_CONTINUITY_SCHEMA_PATH": str(packaged)},
            ):
                service = WorkspaceContinuityProjectionService(
                    session_factory=self.sessions,
                    authority=StubAuthority(self.snapshot),
                    clock=lambda: NOW,
                )

        self.assertEqual(service.read()["projection_state"], "current")

    def test_packaged_runtime_fails_closed_when_bound_schema_is_missing(self) -> None:
        with TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.schema.json"
            with patch.dict(
                os.environ,
                {"WGCF_WORKSPACE_CONTINUITY_SCHEMA_PATH": str(missing)},
            ):
                with self.assertRaises(WorkspaceContinuityProjectionUnavailable):
                    WorkspaceContinuityProjectionService(
                        session_factory=self.sessions,
                        authority=StubAuthority(self.snapshot),
                        clock=lambda: NOW,
                    )

    def _store_readiness(
        self,
        *,
        expires_at: datetime,
        authority_revision: str = REVISION,
        actor: str = "operator-orchestration-service",
    ) -> None:
        readiness = {
            "schema_version": 2,
            "artifact_type": "product-publication-readiness",
            "readiness_id": "product-publication-readiness:test",
            "product_id": "product:console",
            "outcome": "ready",
            "action": "restore",
            "current_publication_posture": "unlisted",
            "target_publication": {
                "posture": "internal",
                "listing_scope": "workspace",
                "audience": "internal",
                "access_class": "authenticated",
            },
            "authority_binding": {"revision": authority_revision},
        }
        readiness["readiness_digest"] = digest(readiness)
        row = ProductPublicationReadinessRecord(
            evaluation_id="product-publication-evaluation:test",
            evaluation_digest="sha256:" + "1" * 64,
            readiness_digest=readiness["readiness_digest"],
            actor=actor,
            request_id="product-publication-request:test",
            idempotency_key="product-publication:test",
            request_digest="sha256:" + "2" * 64,
            authority_revision=authority_revision,
            contract_digest="sha256:" + "3" * 64,
            implementation_ref="4" * 40,
            expires_at=expires_at,
            readiness=readiness,
        )
        with self.sessions.begin() as session:
            session.add(row)


def _snapshot() -> InventorySnapshot:
    lineage = {
        "source": "legacy-migration",
        "source_ref": "git://workspace-governance/source",
        "source_digest": "sha256:" + "5" * 64,
        "intake_entry_version": None,
    }
    last_mutation = {
        "id": "workspace-inventory-lifecycle:restore",
        "action": "restore",
        "idempotency_key": "restore:console",
        "request_ref": "workspace-inventory-lifecycle-request:restore",
        "request_digest": "sha256:" + "6" * 64,
        "readiness_ref": "workspace-inventory-lifecycle-readiness:restore",
        "readiness_digest": "sha256:" + "7" * 64,
        "applied_at": "2026-10-14T20:00:00Z",
    }
    product = {
        "record": {
            "id": "product:console",
            "version": 2,
            "lineage": lineage,
            "last_mutation": last_mutation,
        },
        "posture": "active",
        "maturity": "platform-integrated",
        "lifecycle": "platform-integrated",
        "platform_owner": "platform-engineering",
        "security_owner": "security-architecture",
        "runtime_owner": "governance-operations-console",
        "source_owners": ["governance-operations-console"],
        "stage_supported": False,
        "governed_prod_promotion": False,
        "highest_real_endpoint": "dev-integration",
        "validation_behavior": {
            "posture": "covered",
            "wgcf_graph_role": "product-readiness-aggregate",
            "catalog_refs": [],
            "notes": "test",
        },
    }
    event = {
        "event_id": "workspace-inventory-event:product:console:2",
        "sequence": 1,
        "target": {"kind": "product", "name": "console", "record_id": "product:console"},
        "action": "restore",
        "after": {
            "record_version": 2,
            "record_digest": digest(product),
            "posture": "active",
        },
        "applied_at": "2026-10-14T20:00:00Z",
    }
    event["event_digest"] = digest(event)
    intake = {
        "status": "proposed",
        "decision_source": "operator",
        "owner_route": "platform-engineering",
        "record": {
            "id": "component:temporal",
            "version": 1,
            "source": {
                "class": "direct",
                "ref": "git://workspace-governance/intake",
                "digest": "sha256:" + "8" * 64,
            },
            "decision": {
                "id": "decision:temporal",
                "ref": "git://workspace-governance/intake",
                "digest": "sha256:" + "9" * 64,
                "source": "operator",
                "operator_ref": "operator:test",
                "decided_at": "2026-10-14T19:00:00Z",
            },
            "last_mutation": {
                "id": "intake:temporal",
                "idempotency_key": "intake:temporal",
                "request_ref": "request:temporal",
                "request_digest": "sha256:" + "a" * 64,
                "decision_ref": "decision:temporal",
                "decision_digest": "sha256:" + "9" * 64,
                "applied_at": "2026-10-14T19:00:00Z",
            },
        },
    }
    return InventorySnapshot(
        revision=REVISION,
        records={
            "intake-register": {
                "schema_version": 2,
                "repos": {},
                "products": {},
                "components": {"temporal": intake},
            },
            "repos": {"schema_version": 2, "repos": {}, "retired_repos": {}},
            "products": {"schema_version": 2, "products": {"console": product}},
            "components": {"schema_version": 2, "components": {}},
            "workspace-inventory-history": {"schema_version": 1, "events": [event]},
        },
        file_digests={"contracts/products.yaml": "sha256:" + "b" * 64},
    )


class WorkspaceProductRegisterPageTests(TestCase):
    setUp = WorkspaceContinuityProjectionTests.setUp
    _store_readiness = WorkspaceContinuityProjectionTests._store_readiness

    def add_products(self, count: int = 80) -> None:
        products = self.snapshot.records["products"]["products"]
        template = products["console"]
        for index in range(count):
            name = f"sample-{index:03}"
            value = copy.deepcopy(template)
            value["record"]["id"] = f"product:{name}"
            value["record"]["version"] = 1
            value["record"]["last_mutation"].update({
                "id": f"migration:{name}", "action": "migrate",
                "idempotency_key": f"migration:{name}", "request_ref": None,
                "request_digest": None, "readiness_ref": None, "readiness_digest": None,
            })
            products[name] = value

    def test_pages_cover_filtered_source_and_original_read_is_independent(self) -> None:
        self.add_products()
        ids, cursor = [], None
        while True:
            page = self.service.read_products(cursor=cursor)
            self.assertEqual(page["artifact_type"], "workspace-products-page")
            self.assertEqual(page["page"]["total"], 81)
            self.assertLessEqual(len(page["products"]), 25)
            ids.extend(row["product_id"] for row in page["products"])
            cursor = page["page"]["next_cursor"]
            if cursor is None:
                break
        self.assertEqual(len(ids), 81)
        self.assertEqual(len(set(ids)), 81)
        selected = self.service.read_products(query="sample-079")
        self.assertEqual(selected["page"]["total"], 1)
        self.assertEqual(selected["products"][0]["product_id"], "product:sample-079")
        original = self.service.read_products(product_id="product:sample-079")
        self.assertEqual(len(original["products"]), 1)
        with self.assertRaises(LookupError):
            self.service.read_products(product_id="product:absent")

    def test_invalid_metadata_cannot_be_hidden_by_register_filters(self) -> None:
        self.add_products(1)
        for field, value in (("maturity", None), ("owners", {"source": [None]})):
            with self.subTest(field=field):
                from control_fabric_core.workspace_continuity_projection import _products
                original_products = _products

                def malformed_products(*args, **kwargs):
                    products = original_products(*args, **kwargs)
                    products[0][field] = value
                    return products

                with patch("control_fabric_core.workspace_continuity_projection._products", side_effect=malformed_products):
                    with self.assertRaises(WorkspaceContinuityProjectionUnavailable):
                        self.service.read_products(query="does-not-match")

    def test_cursor_binds_source_revision_and_selection(self) -> None:
        from dataclasses import replace
        self.add_products()
        first = self.service.read_products()
        cursor = first["page"]["next_cursor"]
        with self.assertRaisesRegex(ValueError, "product source or selection changed"):
            self.service.read_products(query="sample", cursor=cursor)
        self.service.authority.value = replace(self.snapshot, revision="c" * 40)
        with self.assertRaisesRegex(ValueError, "product source or selection changed"):
            self.service.read_products(cursor=cursor)

    def test_complete_continuity_batches_latest_readiness_without_losing_evidence(self) -> None:
        from sqlalchemy import event
        self.add_products()
        self._store_readiness(expires_at=NOW + timedelta(minutes=5))
        statements = []
        engine = self.sessions.kw["bind"]
        def record_statement(_connection, _cursor, statement, _parameters, _context, _many):
            if "product_publication_readiness" in statement.lower():
                statements.append(statement)
        event.listen(engine, "before_cursor_execute", record_statement)
        try:
            complete = self.service.read()
        finally:
            event.remove(engine, "before_cursor_execute", record_statement)
        self.assertEqual(len(complete["products"]), 81)
        self.assertEqual(len(statements), 1)
        original = next(row for row in complete["products"] if row["product_id"] == "product:console")
        self.assertTrue(original["publication_readiness"]["actionable"])
        self.assertEqual(self.service.read_products(product_id="product:console")["products"][0], original)
