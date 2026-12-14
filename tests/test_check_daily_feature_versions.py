from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from scripts.check_daily_approval_handoff import HandoffError, PendingData
from scripts.check_daily_feature_versions import check_versions
from tests.test_check_daily_approval_handoff import ApprovalPacket


class TestFeatureVersionEvidence(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        approval = ApprovalPacket(self.root, orders=2)
        approval.write()
        self.approval = approval.path
        self.when = "2026-03-08T06:30:00.123456Z"
        self.path = self.root / "feature-versions.json"
        self.versions = [{
            "entity_type": "seller", "entity_key": "private-seller", "record_id": "s", "version_id": "old",
            "effective_from": "2026-03-07T00:00:00Z", "effective_to": "open",
            "available_from": "2026-03-07T00:00:01Z", "available_to": "open", "state": "active",
        }]
        self.joins = [
            {"order_id": row["order_id"], "joins": {"seller_home": ["private-seller"]}} for row in approval.rows
        ]
        self.used = [
            {"order_id": row["order_id"], "prediction_time": self.when,
             "joins": {"seller_home": {"private-seller": ["s", "old"]}}} for row in approval.rows
        ]
        self.dependencies = {"seller_home": {"entity_type": "seller", "min_entities": 1, "max_entities": 1}}

    def write(self):
        files = {"approval_manifest": {"file": self.approval.name, "sha256": sha256(self.approval.read_bytes()).hexdigest()}}
        for name, rows in (("version_history", self.versions), ("required_joins", self.joins), ("used_versions", self.used)):
            path = self.root / f"{name}.jsonl"
            content = "".join(json.dumps(row) + "\n" for row in rows).encode()
            path.write_bytes(content)
            files[name] = {"file": path.name, "sha256": sha256(content).hexdigest()}
        self.path.write_text(json.dumps({
            "schema": "daily_feature_versions_v1", "feature_dictionary_ref": "fixture-dictionary",
            "interval_semantics_ref": "fixture-clocks", "join_mapping_ref": "fixture-mapping",
            "feature_usage_ref": "fixture-receipt", "dependencies": self.dependencies, "files": files,
        }), encoding="utf-8")

    def check(self):
        self.write()
        return check_versions(self.path)

    def test_versions_reconcile_at_original_clock_without_leaking_ids(self):
        self.used.reverse()
        result = self.check()
        self.assertEqual((result["eligible_orders"], result["verified_version_uses"]), (2, 2))
        self.assertEqual(result["reported_join_coverage"], {
            "seller_home": {"orders_with_entities": 2, "orders_without_entities": 0},
        })
        self.assertEqual(result["status"], "versions_verified")
        self.assertEqual(result["historical_event_coverage"], "not_checked")
        self.assertNotIn("private-", json.dumps(result))

    def test_replacement_at_t_uses_prior_knowledge(self):
        self.versions[0]["available_to"] = self.when
        self.versions.append(dict(self.versions[0], version_id="new", available_from=self.when, available_to="open"))
        self.assertEqual(self.check()["verified_version_uses"], 2)
        self.used[0]["joins"]["seller_home"]["private-seller"][1] = "new"
        with self.assertRaisesRegex(HandoffError, "unique active version"):
            self.check()

    def test_promised_value_effective_at_t_is_visible_if_known_earlier(self):
        self.versions[0]["effective_to"] = self.when
        self.versions.append(dict(self.versions[0], version_id="new", effective_from=self.when, effective_to="open"))
        for row in self.used:
            row["joins"]["seller_home"]["private-seller"][1] = "new"
        self.assertEqual(self.check()["verified_version_uses"], 2)

    def test_early_announcement_of_future_version_does_not_replace_current(self):
        later = "2026-03-08T06:30:00.123457Z"
        self.versions[0]["effective_to"] = later
        self.versions.append(dict(self.versions[0], version_id="new", effective_from=later, effective_to="open"))
        self.assertEqual(self.check()["verified_version_uses"], 2)

    def test_delayed_original_availability_cannot_be_replaced_by_day_close(self):
        self.versions[0]["available_from"] = "2026-03-08T06:30:00.123457Z"
        with self.assertRaisesRegex(HandoffError, "unique active version"):
            self.check()

    def test_clock_drift_in_feature_lookup_fails(self):
        self.used[0]["prediction_time"] = "2026-03-09T04:10:00Z"
        with self.assertRaisesRegex(HandoffError, "approval clock"):
            self.check()

    def test_overlapping_active_versions_fail(self):
        self.versions.append(dict(self.versions[0], version_id="conflict"))
        with self.assertRaisesRegex(HandoffError, "unique active version"):
            self.check()

    def test_withdrawn_version_cannot_be_used(self):
        self.versions[0]["state"] = "withdrawn"
        with self.assertRaisesRegex(HandoffError, "unique active version"):
            self.check()

    def test_duplicate_version_key_fails(self):
        self.versions.append(deepcopy(self.versions[0]))
        with self.assertRaisesRegex(HandoffError, "duplicate version"):
            self.check()

    def test_null_endpoint_and_missing_entity_are_pending(self):
        self.versions[0]["available_to"] = None
        with self.assertRaisesRegex(PendingData, "available_to"):
            self.check()
        self.versions.clear()
        with self.assertRaisesRegex(PendingData, "Missing version history"):
            self.check()

    def test_feature_join_identity_must_match_independently_declared_mapping(self):
        self.used[1]["joins"]["seller_home"] = {"other-seller": ["s", "old"]}
        with self.assertRaisesRegex(HandoffError, "Selected entity keys differ"):
            self.check()

    def test_required_join_cannot_be_silently_omitted(self):
        self.joins[0]["joins"]["seller_home"] = []
        with self.assertRaisesRegex(HandoffError, "dependency cardinality"):
            self.check()

    def test_partial_rows_cannot_override_reconciled_denominator(self):
        self.used.pop()
        with self.assertRaisesRegex(PendingData, "Version usage does not cover all"):
            self.check()
        self.joins.pop()
        with self.assertRaisesRegex(PendingData, "Required joins do not cover all"):
            self.check()

    def test_optional_one_to_many_join_can_include_explicit_zero(self):
        self.dependencies["seller_home"].update(min_entities=0, max_entities="many")
        self.joins[0]["joins"]["seller_home"] = ["private-seller", "second-seller"]
        self.versions.append(dict(self.versions[0], entity_key="second-seller", record_id="s2"))
        self.used[0]["joins"]["seller_home"]["second-seller"] = ["s2", "old"]
        self.joins[1]["joins"]["seller_home"] = []
        self.used[1]["joins"]["seller_home"] = {}
        result = self.check()
        self.assertEqual(result["verified_version_uses"], 2)
        self.assertEqual(result["reported_join_coverage"], {
            "seller_home": {"orders_with_entities": 1, "orders_without_entities": 1},
        })

    def test_stale_approval_manifest_cannot_be_reused(self):
        self.write()
        self.approval.write_bytes(self.approval.read_bytes() + b"\n")
        with self.assertRaisesRegex(HandoffError, "SHA-256 mismatch in manifest"):
            check_versions(self.path)


if __name__ == "__main__":
    unittest.main()
