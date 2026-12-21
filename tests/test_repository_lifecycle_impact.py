from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from control_fabric_core.repository_lifecycle_impact import ImpactUnavailable, RepositoryImpact


class RepositoryImpactTest(TestCase):
    def setUp(self):
        self.binding = {"provider": "github", "provider_repository_id": "4", "full_name": "example/source"}
        self.entry = {"provider_repository": self.binding, "posture": "active"}
        self.data = {"repos": {"repos": {"source": self.entry}}, "products": {"products": {}},
                     "components": {"components": {}}}
        self.inventory = Mock()
        self.inventory.snapshot.return_value = SimpleNamespace(records=self.data)
        self.internal = Mock(instance_id="one")
        self.internal.store.read_by_provider.return_value = None
        self.internal.store.repository_referrers.return_value = []
        self.reader = RepositoryImpact(self.inventory, self.internal)

    def test_counts_consumers_once_and_detects_new_dependencies(self):
        initial = self.reader.assess("4", "archive-provider")
        self.assertEqual(initial["blocking_finding_count"], 0)
        self.data["products"]["products"]["one"] = {"posture": "active", "source_owners": ["source"], "runtime_owner": "source"}
        self.data["components"]["components"]["two"] = {"posture": "suspended", "owner_repo": "source"}
        self.data["repos"]["repos"]["three"] = {"posture": "active", "allowed_authoritative_refs": ["source"]}
        self.data["repos"]["repos"]["old"] = {"posture": "retired", "allowed_authoritative_refs": ["source"]}
        after = self.reader.assess("4", "archive-provider")
        self.assertNotEqual(initial["impact_assessment_ref"], after["impact_assessment_ref"])
        self.assertEqual(after["blocking_finding_count"], 3)
        self.assertEqual(after["consumers"], {"products": 1, "components": 1, "repos": 1})
        self.assertEqual(self.reader.assess("4", "unarchive-provider")["blocking_finding_count"], 0)

    def test_private_consumer_changes_the_approval_without_exposing_its_name(self):
        before = self.reader.assess("4", "archive-provider")
        self.internal.store.repository_referrers.return_value = [("repo:private-consumer", "digest")]
        after = self.reader.assess("4", "archive-provider")
        self.assertEqual(after["consumers"]["repos"], 1)
        self.assertEqual(after["blocking_finding_count"], 1)
        self.assertNotEqual(before["impact_assessment_ref"], after["impact_assessment_ref"])
        self.assertNotIn("private-consumer", str(after))

    def test_internal_registration_must_be_unique_current_and_exact(self):
        self.internal.store.read_by_provider.return_value = {
            "record": dict(self.entry, phase="inventory"), "receipt": {"record_id": "repo:source", "receipt_digest": "v1"},
        }
        with self.assertRaises(ImpactUnavailable):
            self.reader.assess("4", "archive-provider")
        self.data["repos"]["repos"].clear()
        self.assertEqual(self.reader.assess("4", "archive-provider")["full_name"], "example/source")
        self.internal.store.read_by_provider.assert_called_with(instance_id="one", provider="github", provider_repository_id="4")
        for field, invalid in (("phase", "intake"), ("posture", "retired"), ("provider_repository", {})):
            self.internal.store.read_by_provider.return_value["record"] = dict(self.entry, phase="inventory") | {field: invalid}
            with self.assertRaises(ImpactUnavailable):
                self.reader.assess("4", "archive-provider")
