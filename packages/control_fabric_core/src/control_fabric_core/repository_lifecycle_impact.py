"""Read the selected registration and its recorded consumers. No project content leaves WGCF."""
from __future__ import annotations

from .canonical_json import canonical_digest
from .instance_records import InstanceRecordError
from .workspace_inventory_contracts import InventoryRequestError, InventoryUnavailable


class ImpactUnavailable(RuntimeError):
    pass


class RepositoryImpact:
    def __init__(self, inventory, internal):
        self.inventory = inventory
        self.internal = internal

    def assess(self, repository_id: str, action: str) -> dict:
        try:
            private = self.internal.store.read_by_provider(
                instance_id=self.internal.instance_id, provider="github", provider_repository_id=repository_id,
            )
            rows = self.inventory.snapshot().records
            repos = rows["repos"]["repos"]
            matches = [(name, row) for name, row in repos.items()
                       if (row.get("provider_repository") or {}).get("provider_repository_id") == repository_id]
            if private:
                if private["record"].get("phase") != "inventory":
                    raise ImpactUnavailable("Registration is incomplete.")
                name = private["receipt"]["record_id"].removeprefix("repo:")
                if name in repos:
                    raise ImpactUnavailable("Conflicting repository registrations.")
                matches.append((name, private["record"]))
            if len(matches) != 1:
                raise ImpactUnavailable("An exact registration is required.")
            name, record = matches[0]
            binding = record["provider_repository"]
            if (record["posture"] != "active" or binding["provider"] != "github"
                    or binding["provider_repository_id"] != repository_id):
                raise ImpactUnavailable("An active GitHub registration is required.")

            consumers = [
                ["repos", record_id, digest]
                for record_id, digest in self.internal.store.repository_referrers(
                    instance_id=self.internal.instance_id, name=name,
                )
            ]
            for collection, fields in (
                ("repos", ("allowed_authoritative_refs",)),
                ("products", ("source_owners", "platform_owner", "security_owner", "runtime_owner")),
                ("components", ("owner_repo", "security_owner")),
            ):
                for key, item in rows[collection][collection].items():
                    if (collection == "repos" and key == name) or item["posture"] == "retired":
                        continue
                    if any(name in v if isinstance(v, list) else v == name for v in (item.get(f) for f in fields)):
                        consumers.append([collection, key, canonical_digest(item)])
            evidence = {"action": action, "repository": binding, "record": canonical_digest(record),
                        "source": private["receipt"]["receipt_digest"] if private else "inventory",
                        "consumers": sorted(consumers)}
            digest = canonical_digest(evidence)
            return {
                "repository_id": repository_id, "action": action, "full_name": binding["full_name"],
                "impact_assessment_ref": {"uri": "wgcf://repository-lifecycle/impact/" + digest[7:], "digest": digest},
                "finding_count": len(consumers),
                "blocking_finding_count": len(consumers) if action == "archive-provider" else 0,
                "consumers": {k: sum(c[0] == k for c in consumers) for k in ("repos", "products", "components")},
            }
        except (InstanceRecordError, InventoryUnavailable, InventoryRequestError, KeyError, TypeError, AttributeError) as exc:
            raise ImpactUnavailable("Current registrations cannot be verified.") from exc
