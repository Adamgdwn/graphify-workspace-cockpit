from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from backend import main
from backend.routes import decisions


def _client_with_local_decisions(monkeypatch, tmp_path: Path) -> tuple[TestClient, Path]:
    decisions_file = tmp_path / "state" / "decisions.json"
    monkeypatch.setattr(main, "DECISIONS_FILE", decisions_file)
    monkeypatch.setattr(main, "_supabase_client", None)
    return TestClient(main.app), decisions_file


def _create_decision(client: TestClient) -> dict:
    response = client.post(
        "/decisions",
        json={
            "target_id": "proof-target",
            "label": "Original choice",
            "classification": "monitor",
            "rationale": "Original rationale.",
        },
    )
    assert response.status_code == 201
    return response.json()


def _orientation_digest(fill: str = "a") -> str:
    return f"sha256:{fill * 64}"


def _external_digest(receipt: dict[str, object]) -> str:
    canonical = json.dumps(
        receipt, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(canonical).hexdigest()}"


def test_first_receipt_is_persisted_and_its_external_digest_is_exact(monkeypatch, tmp_path: Path) -> None:
    client, decisions_file = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)

    response = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest()},
    )

    assert response.status_code == 201
    envelope = response.json()
    receipt = envelope["decision_receipt"]
    assert envelope["decision_receipt_digest"] == _external_digest(receipt)
    assert receipt["contract_version"] == "decision-proof-receipt/1.0"
    assert receipt["recorded_actor_label"] == "local"
    assert receipt["prior_receipt_identity"] is None
    assert receipt["prior_receipt_digest"] is None
    persisted = json.loads(decisions_file.read_text())
    assert persisted[0]["proof_receipts"] == [envelope]


def test_receipt_rejects_malformed_or_replayed_digest_and_missing_decision(monkeypatch, tmp_path: Path) -> None:
    client, _ = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)

    malformed = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": "sha256:" + "A" * 64},
    )
    assert malformed.status_code == 422
    missing = client.post(
        "/decisions/not-a-decision/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest()},
    )
    assert missing.status_code == 404
    assert client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest()},
    ).status_code == 201
    replay = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest()},
    )
    assert replay.status_code == 409


def test_receipt_rejects_a_snapshot_with_control_characters(monkeypatch, tmp_path: Path) -> None:
    client, _ = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)
    assert client.patch(
        f"/decisions/{decision['id']}",
        json={"rationale": "line one" + chr(10) + "line two"},
    ).status_code == 200

    response = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest()},
    )

    assert response.status_code == 422


def test_receipt_snapshots_are_immutable_and_chain_in_append_order(monkeypatch, tmp_path: Path) -> None:
    client, _ = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)
    first = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("a")},
    )
    assert first.status_code == 201
    first_envelope = first.json()

    patch = client.patch(
        f"/decisions/{decision['id']}",
        json={"label": "Revised choice", "rationale": "Revised rationale."},
    )
    assert patch.status_code == 200
    second = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("b")},
    )
    assert second.status_code == 201
    second_envelope = second.json()

    listing = client.get(f"/decisions/{decision['id']}/proof-receipts")
    assert listing.status_code == 200
    assert listing.json() == [first_envelope, second_envelope]
    assert first_envelope["decision_receipt"]["choice"] == "Original choice"
    assert first_envelope["decision_receipt"]["rationale"] == "Original rationale."
    assert second_envelope["decision_receipt"]["choice"] == "Revised choice"
    assert second_envelope["decision_receipt"]["prior_receipt_identity"] == (
        first_envelope["decision_receipt"]["immutable_receipt_id"]
    )
    assert second_envelope["decision_receipt"]["prior_receipt_digest"] == (
        first_envelope["decision_receipt_digest"]
    )
    resolved = client.get(
        f"/decisions/{decision['id']}/proof-receipts/"
        f"{second_envelope['decision_receipt']['immutable_receipt_id']}"
    )
    assert resolved.status_code == 200
    assert resolved.json() == second_envelope


def test_no_patch_revisions_are_distinct_and_chain_in_append_order(monkeypatch, tmp_path: Path) -> None:
    client, _ = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)
    first = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("a")},
    ).json()
    second_response = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("b")},
    )

    assert second_response.status_code == 201
    second = second_response.json()
    assert second["decision_receipt"]["revision_id"] != first["decision_receipt"]["revision_id"]
    assert second["decision_receipt"]["immutable_receipt_id"] != first["decision_receipt"]["immutable_receipt_id"]
    assert second["decision_receipt"]["prior_receipt_identity"] == first["decision_receipt"]["immutable_receipt_id"]


def test_receipt_sequence_corruption_is_rejected_without_exposure_or_append(monkeypatch, tmp_path: Path) -> None:
    client, decisions_file = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)
    first = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("a")},
    ).json()
    second = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("b")},
    ).json()
    persisted = json.loads(decisions_file.read_text())
    receipts = persisted[0]["proof_receipts"]
    receipts[0]["decision_receipt"] = "not-an-object"
    decisions_file.write_text(json.dumps(persisted))

    assert client.get(f"/decisions/{decision['id']}/proof-receipts").status_code == 409
    assert client.get(
        f"/decisions/{decision['id']}/proof-receipts/"
        f"{second['decision_receipt']['immutable_receipt_id']}"
    ).status_code == 409
    assert client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("c")},
    ).status_code == 409
    assert len(json.loads(decisions_file.read_text())[0]["proof_receipts"]) == 2
    assert first["decision_receipt"]["immutable_receipt_id"] != second["decision_receipt"]["immutable_receipt_id"]


def test_digest_mismatch_duplicate_identities_and_broken_chain_are_rejected(monkeypatch, tmp_path: Path) -> None:
    client, decisions_file = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)
    first = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("a")},
    ).json()
    second = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("b")},
    ).json()

    for field, value in (
        ("decision_receipt_digest", _orientation_digest("f")),
        ("revision_id", first["decision_receipt"]["revision_id"]),
        ("immutable_receipt_id", first["decision_receipt"]["immutable_receipt_id"]),
        ("prior_receipt_identity", str(uuid.uuid4())),
    ):
        persisted = json.loads(decisions_file.read_text())
        envelope = persisted[0]["proof_receipts"][1]
        if field == "decision_receipt_digest":
            envelope[field] = value
        else:
            envelope["decision_receipt"][field] = value
            envelope["decision_receipt_digest"] = _external_digest(envelope["decision_receipt"])
        decisions_file.write_text(json.dumps(persisted))

        assert client.get(f"/decisions/{decision['id']}/proof-receipts").status_code == 409

        persisted[0]["proof_receipts"][1] = second
        decisions_file.write_text(json.dumps(persisted))


def test_generated_uuid_collision_rejects_without_append(monkeypatch, tmp_path: Path) -> None:
    client, decisions_file = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)
    first = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("a")},
    ).json()
    monkeypatch.setattr(
        decisions.uuid,
        "uuid4",
        lambda: uuid.UUID(first["decision_receipt"]["immutable_receipt_id"]),
    )

    response = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("b")},
    )

    assert response.status_code == 409
    assert len(json.loads(decisions_file.read_text())[0]["proof_receipts"]) == 1


def test_null_sealed_receipt_field_is_rejected_despite_matching_digest(monkeypatch, tmp_path: Path) -> None:
    client, decisions_file = _client_with_local_decisions(monkeypatch, tmp_path)
    decision = _create_decision(client)
    envelope = client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("a")},
    ).json()
    persisted = json.loads(decisions_file.read_text())
    receipt = persisted[0]["proof_receipts"][0]["decision_receipt"]
    receipt["choice"] = None
    persisted[0]["proof_receipts"][0]["decision_receipt_digest"] = _external_digest(receipt)
    decisions_file.write_text(json.dumps(persisted))

    assert client.get(f"/decisions/{decision['id']}/proof-receipts").status_code == 409
    assert client.get(
        f"/decisions/{decision['id']}/proof-receipts/"
        f"{envelope['decision_receipt']['immutable_receipt_id']}"
    ).status_code == 409
    assert client.post(
        f"/decisions/{decision['id']}/proof-receipts",
        json={"orientation_payload_digest": _orientation_digest("b")},
    ).status_code == 409
