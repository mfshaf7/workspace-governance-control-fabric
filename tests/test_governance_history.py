from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import sys
import tempfile
from pathlib import Path
from unittest import TestCase

from jsonschema import Draft202012Validator
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "packages/control_fabric_core/src"))

from control_fabric_core.db.models import (  # noqa: E402
    Base,
    ControlReceipt,
    EscalationRecord,
    LedgerEvent,
    LifecycleTransitionReadinessRecord,
    ReadinessDecision,
    SourceSnapshot,
)
from control_fabric_core.governance_history import (  # noqa: E402
    GovernanceHistoryAuthorizer,
    GovernanceHistoryNotFound,
    GovernanceHistoryRequestError,
    GovernanceHistoryService,
    GovernanceHistoryUnauthorized,
)


class GovernanceHistoryTests(TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        database = Path(self.temp.name) / "history.sqlite"
        self.engine = create_engine(f"sqlite:///{database}")
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.service = GovernanceHistoryService(self.sessions)
        self.now = datetime.now(UTC).replace(microsecond=0)
        self._seed()

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp.cleanup()

    def _seed(self) -> None:
        with self.sessions.begin() as session:
            session.add(
                SourceSnapshot(
                    snapshot_id="source-snapshot:test",
                    actor="agent-gary",
                    source_roots=[],
                    authority_refs=[],
                    digests={},
                    excluded_refs=[],
                    created_at=self.now - timedelta(minutes=5),
                )
            )
            session.add(
                ControlReceipt(
                    receipt_id="control-receipt:test",
                    source_snapshot_id="source-snapshot:test",
                    target="component:console",
                    profile_id="dev-integration",
                    outcome="success",
                    findings=[],
                    suppressed_output_summary={"line_count": 12},
                    artifact_refs=[
                        {"ref": "artifact://wgcf/validation/one"},
                        {"ref": "file:///tmp/raw.log"},
                    ],
                    next_required_action={"authority": "operator", "code": "inspect"},
                    created_at=self.now - timedelta(minutes=4),
                )
            )
            session.add(
                ReadinessDecision(
                    decision_id="readiness-decision:test",
                    target="prototype:alpha",
                    profile_id="dev-integration",
                    outcome="blocked",
                    reasons=[{"code": "evidence-missing", "detail": "not projected"}],
                    authority_refs=[{"ref": "workspace-governance://project-lifecycle"}],
                    receipt_refs=[{"ref": "receipt://wgcf/readiness/one"}],
                    escalation_path_when_blocked={
                        "authority": "workspace-prototype-studio",
                        "code": "repair-evidence",
                    },
                    created_at=self.now - timedelta(minutes=3),
                )
            )
            session.add(
                LifecycleTransitionReadinessRecord(
                    evaluation_id="lifecycle-transition:test",
                    evaluation_digest="sha256:" + "1" * 64,
                    readiness_digest="sha256:" + "2" * 64,
                    actor="operator-orchestration-service",
                    transition_id="prototype-to-delivery",
                    source_revision="a" * 40,
                    contract_digest="sha256:" + "3" * 64,
                    implementation_ref="b" * 40,
                    outcome="ready",
                    expires_at=self.now + timedelta(hours=1),
                    readiness={
                        "evidence_refs": [
                            {"ref": "oos://lifecycle-transitions/transition-1"},
                            {"ref": "/tmp/private-output.json"},
                        ],
                        "next_action": {
                            "authority": "operator-orchestration-service",
                            "code": "apply-transition",
                        },
                        "secret_token": "must-not-appear",
                    },
                    created_at=self.now - timedelta(minutes=2),
                )
            )
            session.add(
                EscalationRecord(
                    escalation_id="escalation:test",
                    trigger_id="prototype:alpha",
                    target_system="operator-orchestration-service",
                    owner_repo="workspace-prototype-studio",
                    required_record="prototype-evidence-repair",
                    evidence_refs=[{"ref": "openproject://work_packages/1198"}],
                    operator_action_required="Repair the missing Prototype evidence reference.",
                    created_at=self.now - timedelta(minutes=1),
                )
            )
            session.add(
                LedgerEvent(
                    event_id="ledger-event:test",
                    event_time=self.now,
                    actor="agent-gary",
                    action="governance.history.tested",
                    target="prototype:alpha",
                    source_snapshot_id=None,
                    outcome="success",
                    receipt_refs=[{"ref": "receipt://wgcf/history/test"}],
                )
            )

    def test_list_is_chronological_bounded_and_safe(self) -> None:
        result = self.service.list(limit=3)

        self.assertEqual(result["projection_state"], "complete")
        self.assertEqual(result["page"]["returned"], 3)
        self.assertTrue(result["page"]["has_more"])
        self.assertIsNotNone(result["page"]["next_cursor"])
        self.assertEqual(result["records"][0]["source"], "ledger-events")
        self.assertNotIn("must-not-appear", json.dumps(result))
        self.assertNotIn("file:///tmp/raw.log", json.dumps(result))
        self.assertNotIn("/tmp/private-output.json", json.dumps(result))

    def test_keyset_pages_do_not_repeat_records(self) -> None:
        first = self.service.list(limit=2)
        second = self.service.list(limit=2, cursor=first["page"]["next_cursor"])

        first_ids = {record["history_id"] for record in first["records"]}
        second_ids = {record["history_id"] for record in second["records"]}
        self.assertFalse(first_ids & second_ids)

    def test_candidate_windows_retain_safe_references_and_bind_search(self) -> None:
        expected = self.service.list(category="escalation", subject="alpha")["records"]
        self.assertEqual(len(expected), 1)
        cursor = None
        matches = []
        for _ in range(30):
            page = self.service.list(literal="1198", limit=1, window=True, cursor=cursor)
            self.assertEqual(len(page["records"]), len(page["page"]["positions"]))
            matches.extend(page["records"])
            cursor = page["page"]["next_cursor"]
            if not cursor:
                break
            with self.assertRaises(GovernanceHistoryRequestError):
                self.service.list(literal="changed", window=True, cursor=cursor)
        self.assertIsNone(cursor)
        self.assertIn(expected[0], matches)
        self.assertEqual(self.service.list(literal="mustnotappear", window=True)["records"], [])
        for term in ("", "ab", "a b", "x" * 129):
            with self.assertRaises(GovernanceHistoryRequestError):
                self.service.list(literal=term, window=True)
        with self.assertRaises(GovernanceHistoryRequestError):
            self.service.list(literal="1198", window=True, summary=True)

    def test_filters_and_detail_preserve_owner_routes(self) -> None:
        result = self.service.list(category="escalation", subject="ALPHA")

        self.assertEqual(result["page"]["returned"], 1)
        record = result["records"][0]
        self.assertEqual(record["next_action"]["authority"], "workspace-prototype-studio")
        self.assertEqual(
            record["evidence_routes"],
            [{"ref": "openproject://work_packages/1198", "route_type": "openproject"}],
        )
        detail = self.service.detail(record["history_id"])
        self.assertEqual(detail["record"], record)

    def test_malformed_cursor_and_identifier_fail_closed(self) -> None:
        with self.assertRaisesRegex(GovernanceHistoryRequestError, "cursor is malformed"):
            self.service.list(cursor="not-a-cursor")
        with self.assertRaises(GovernanceHistoryNotFound):
            self.service.detail("not-a-history-id")

    def test_missing_source_table_is_explicitly_partial(self) -> None:
        database = Path(self.temp.name) / "partial.sqlite"
        engine = create_engine(f"sqlite:///{database}")
        LedgerEvent.__table__.create(engine)
        sessions = sessionmaker(bind=engine, expire_on_commit=False)
        with sessions.begin() as session:
            session.add(
                LedgerEvent(
                    event_id="ledger-event:partial",
                    event_time=self.now,
                    actor="agent-gary",
                    action="history.partial.tested",
                    target="component:console",
                    outcome="success",
                    receipt_refs=[],
                )
            )

        result = GovernanceHistoryService(sessions).list(limit=10)

        self.assertEqual(result["projection_state"], "partial")
        self.assertEqual(result["records"][0]["source"], "ledger-events")
        self.assertTrue(any(source["state"] == "unavailable" for source in result["sources"]))
        engine.dispose()

    def test_dedicated_reader_authentication_is_fail_closed(self) -> None:
        authorizer = GovernanceHistoryAuthorizer(
            caller_id="governance-operations-console",
            caller_secret="s" * 32,
        )
        authorizer.authorize("governance-operations-console", "s" * 32)
        with self.assertRaises(GovernanceHistoryUnauthorized):
            authorizer.authorize("operator-orchestration-service", "s" * 32)
        with self.assertRaises(GovernanceHistoryUnauthorized):
            authorizer.authorize("governance-operations-console", "wrong")

    def test_list_and_detail_match_the_public_projection_schema(self) -> None:
        schema = json.loads(
            (REPO_ROOT / "schemas/governance-history-projection.schema.json").read_text(
                encoding="utf-8",
            )
        )
        validator = Draft202012Validator(schema)
        listed = self.service.list(limit=5)
        detail = self.service.detail(listed["records"][0]["history_id"])

        validator.validate(listed)
        validator.validate(detail)

    def test_focused_index_retains_denials_and_hides_only_routine_reads(self) -> None:
        from sqlalchemy import inspect
        indexes = inspect(self.engine).get_indexes("ledger_events")
        self.assertIn("ix_history_ledger_focused", {i["name"] for i in indexes})
        at = self.now + timedelta(minutes=1)
        outcomes = ["denied", "rejected", "blocked", "error", "failed", "invalid", "succeeded"]
        with self.sessions.begin() as session:
            session.add_all(LedgerEvent(
                event_id="read-" + status, event_time=at, actor="operator",
                action="artifact.registry.read", target="history", outcome=status, receipt_refs=[],
            ) for status in outcomes)
        result = self.service.list(start=at.isoformat(), window=True, focused=True, summary=True, limit=8)
        self.assertEqual({r["outcome"] for r in result["records"]}, set(outcomes[:-1]))

    def test_global_key_budget_ties_and_bound_filters(self) -> None:
        from sqlalchemy import event
        at = self.now + timedelta(minutes=1)
        with self.sessions.begin() as session:
            session.add_all(LedgerEvent(
                event_id=f"ledger-{i}", event_time=at, actor="operator",
                action="artifact.registry.read" if i >= 517 else "created",
                target="example", outcome="failed" if i == 599 else "succeeded",
                receipt_refs=[],
            ) for i in range(600))
        calls = []
        event.listen(self.engine, "before_cursor_execute", lambda *args: calls.append(args[2]))
        query = dict(start=at.isoformat(), end=(at + timedelta(seconds=1)).isoformat(),
                     window=True, focused=True)
        head = self.service.list(limit=8, **query)
        self.assertEqual(len(head["records"]), 8)
        self.assertEqual(sum(s["scanned"] for s in head["sources"]), 8)
        self.assertEqual(len(calls), 2)
        calls.clear()
        recent = self.service.list(summary=True, limit=8, **query)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("receipt_refs", calls[-1])
        self.assertTrue(all(not r["evidence_routes"] for r in recent["records"]))
        calls.clear()
        self.assertEqual(self.service.list(summary=True, limit=8, **query), recent)
        self.assertEqual(len(calls), 1)
        with self.sessions.begin() as session:
            session.add(LedgerEvent(event_id="z-new", event_time=at, actor="operator",
                                    action="created", target="test", outcome="succeeded"))
        self.assertEqual(self.service.list(summary=True, limit=8, **query)["records"][0]["subject"], "test")
        with self.sessions.begin() as session:
            session.delete(session.get(LedgerEvent, "z-new"))
        self.assertEqual(len(head["page"]["positions"]), 8)
        self.assertEqual(head["page"]["next_cursor"], head["page"]["positions"][-1])
        with self.assertRaises(GovernanceHistoryRequestError):
            self.service.list(cursor=head["page"]["next_cursor"], focused=False)
        with self.assertRaises(GovernanceHistoryRequestError):
            self.service.list(start=at.isoformat(), end=at.isoformat())
        with self.assertRaises(GovernanceHistoryRequestError):
            self.service.list(start="2026-01-01T06:00")
        seen = []
        cursor = None
        for _ in range(8):
            page = self.service.list(limit=93, cursor=cursor, **query)
            seen.extend(page["records"])
            cursor = page["page"]["next_cursor"]
            if not cursor:
                break
        self.assertIsNone(cursor)
        self.assertEqual(len({r["history_id"] for r in seen}), 518)
        self.assertEqual(len(seen), 518)
        calls.clear()
        dense = self.service.list(limit=100, literal="example", **query)
        self.assertEqual(len(dense["records"]), 100)
        self.assertEqual(sum(s["scanned"] for s in dense["sources"]), 100)
        self.assertEqual(len(calls), 2)
        sparse = self.service.list(limit=100, literal="nonmatching", **query)
        self.assertEqual(sparse["records"], [])
        self.assertTrue(sparse["page"]["next_cursor"])
        self.assertEqual(sum(s["scanned"] for s in sparse["sources"]), 100)
        self.assertEqual(len([r for r in seen if r["outcome"] == "failed"]), 1)
        self.assertEqual(head["records"], seen[:8])
        schema = json.loads((REPO_ROOT / "schemas/governance-history-projection.schema.json").read_text())
        Draft202012Validator(schema).validate(head)
        self.assertEqual(self.service.list(end=at.isoformat())["records"][0]["subject"], "prototype:alpha")
