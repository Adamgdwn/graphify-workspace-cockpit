"""Decision ledger route group."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

DecisionClassification = Literal["invest", "client-ready", "monitor", "archive", "paused"]


class CreateDecisionRequest(BaseModel):
    target_id: str
    label: str = ""
    classification: DecisionClassification
    rationale: str = ""


class PatchDecisionRequest(BaseModel):
    classification: Optional[DecisionClassification] = None
    rationale: Optional[str] = None
    label: Optional[str] = None
    status: Optional[Literal["active", "retired"]] = None


class CreateDecisionProofReceiptRequest(BaseModel):
    orientation_payload_digest: str


_ORIENTATION_PAYLOAD_DIGEST_LENGTH = len("sha256:") + 64


def _is_sha256_digest(value: object) -> bool:
    if not isinstance(value, str) or len(value) != _ORIENTATION_PAYLOAD_DIGEST_LENGTH:
        return False
    return value.startswith("sha256:") and all(
        character in "0123456789abcdef" for character in value[len("sha256:") :]
    )


def _reject_non_canonical_string(value: str) -> None:
    if any(ord(character) < 0x20 or 0xD800 <= ord(character) <= 0xDFFF for character in value):
        raise ValueError("receipt strings cannot contain control characters or lone surrogates")


def _canonical_receipt_json(value: dict[str, str | None]) -> bytes:
    """Serialize this route's string-or-null receipt shape for its SHA-256 digest."""
    if not all(isinstance(key, str) for key in value):
        raise ValueError("receipt object keys must be strings")
    pairs: list[str] = []
    for key in sorted(value, key=lambda item: item.encode("utf-16-be")):
        item = value[key]
        if item is not None and not isinstance(item, str):
            raise ValueError("receipt values must be strings or null")
        _reject_non_canonical_string(key)
        pairs.append(
            f"{json.dumps(key, ensure_ascii=False, separators=(',', ':'))}:"
            f"{'null' if item is None else _canonical_receipt_string(item)}"
        )
    return ("{" + ",".join(pairs) + "}").encode("utf-8")


def _canonical_receipt_string(value: str) -> str:
    _reject_non_canonical_string(value)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _receipt_digest(receipt: dict[str, str | None]) -> str:
    return "sha256:" + hashlib.sha256(_canonical_receipt_json(receipt)).hexdigest()


_RECEIPT_FIELDS = frozenset(
    {
        "contract_version",
        "decision_id",
        "revision_id",
        "immutable_receipt_id",
        "recorded_actor_label",
        "recorded_at",
        "choice",
        "rationale",
        "classification",
        "status",
        "orientation_payload_digest",
        "prior_receipt_identity",
        "prior_receipt_digest",
    }
)

_NULLABLE_RECEIPT_FIELDS = frozenset(
    {"prior_receipt_identity", "prior_receipt_digest"}
)


def _is_uuid_identity(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def _validated_receipt_sequence(decision: dict) -> list[dict]:
    """Return the stored immutable receipt sequence or reject corrupt storage."""
    receipts = decision.get("proof_receipts", [])
    if not isinstance(receipts, list):
        raise HTTPException(status_code=409, detail="Decision proof receipt storage is invalid.")

    revision_ids: set[str] = set()
    receipt_ids: set[str] = set()
    orientations: set[str] = set()
    previous_receipt: dict[str, str | None] | None = None
    previous_digest: str | None = None
    for envelope in receipts:
        if not isinstance(envelope, dict) or set(envelope) != {
            "decision_receipt",
            "decision_receipt_digest",
        }:
            raise HTTPException(status_code=409, detail="Decision proof receipt storage is invalid.")
        receipt = envelope["decision_receipt"]
        digest = envelope["decision_receipt_digest"]
        if not isinstance(receipt, dict) or set(receipt) != _RECEIPT_FIELDS:
            raise HTTPException(status_code=409, detail="Decision proof receipt storage is invalid.")
        if any(
            not isinstance(value, str)
            for field, value in receipt.items()
            if field not in _NULLABLE_RECEIPT_FIELDS
        ) or any(
            value is not None and not isinstance(value, str)
            for field, value in receipt.items()
            if field in _NULLABLE_RECEIPT_FIELDS
        ):
            raise HTTPException(status_code=409, detail="Decision proof receipt storage is invalid.")
        if (
            receipt["contract_version"] != "decision-proof-receipt/1.0"
            or receipt["decision_id"] != str(decision.get("id"))
            or not _is_uuid_identity(receipt["revision_id"])
            or not _is_uuid_identity(receipt["immutable_receipt_id"])
            or not _is_sha256_digest(receipt["orientation_payload_digest"])
            or not isinstance(digest, str)
        ):
            raise HTTPException(status_code=409, detail="Decision proof receipt storage is invalid.")
        try:
            digest_matches = digest == _receipt_digest(receipt)
        except ValueError:
            digest_matches = False
        if not digest_matches:
            raise HTTPException(status_code=409, detail="Decision proof receipt storage is invalid.")

        revision_id = receipt["revision_id"]
        receipt_id = receipt["immutable_receipt_id"]
        orientation_digest = receipt["orientation_payload_digest"]
        if (
            revision_id in revision_ids
            or receipt_id in receipt_ids
            or revision_id == receipt_id
            or orientation_digest in orientations
        ):
            raise HTTPException(status_code=409, detail="Decision proof receipt storage is invalid.")
        expected_prior_identity = (
            previous_receipt["immutable_receipt_id"] if previous_receipt else None
        )
        if (
            receipt["prior_receipt_identity"] != expected_prior_identity
            or receipt["prior_receipt_digest"] != previous_digest
        ):
            raise HTTPException(status_code=409, detail="Decision proof receipt storage is invalid.")
        revision_ids.add(revision_id)
        receipt_ids.add(receipt_id)
        orientations.add(orientation_digest)
        previous_receipt = receipt
        previous_digest = digest
    return receipts


@dataclass(frozen=True)
class DecisionDeps:
    supabase_client: Callable[[], object | None]
    decisions_file: Callable[[], Path]
    write_json_atomic: Callable[[Path, list[dict]], None]


def load_decisions(deps: DecisionDeps) -> list[dict]:
    client = deps.supabase_client()
    if client:
        resp = client.table("decisions").select("*").order("created_at", desc=True).execute()
        return resp.data or []
    decisions_file = deps.decisions_file()
    if decisions_file.exists():
        try:
            return json.loads(decisions_file.read_text())
        except Exception:
            return []
    return []


def save_decisions(decisions: list[dict], deps: DecisionDeps) -> None:
    if deps.supabase_client():
        return
    deps.write_json_atomic(deps.decisions_file(), decisions)


def upsert_decision(record: dict, deps: DecisionDeps) -> None:
    client = deps.supabase_client()
    if client:
        client.table("decisions").upsert(record).execute()
        return
    decisions = load_decisions(deps)
    for i, decision in enumerate(decisions):
        if decision["id"] == record["id"]:
            decisions[i] = record
            save_decisions(decisions, deps)
            return
    decisions.append(record)
    save_decisions(decisions, deps)


def list_decisions_response(
    request: Request,
    *,
    load_records: Callable[[], list[dict]],
    etag: Callable[[list | dict], str],
    track_device: Callable[[str], None],
):
    decisions = load_records()
    tag = etag(decisions)
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304)
    track_device(getattr(request.state, "user_id", "local"))
    return JSONResponse(content=decisions, headers={"ETag": tag})


def create_decision_record(
    req: CreateDecisionRequest,
    request: Request,
    *,
    upsert_record: Callable[[dict], None],
) -> dict:
    if not req.target_id.strip():
        raise HTTPException(status_code=422, detail="target_id must not be blank.")
    now = datetime.now(tz=timezone.utc).isoformat()
    record = {
        "id": str(uuid.uuid4()),
        "target_type": "project",
        "target_id": req.target_id.strip(),
        "label": req.label.strip() or req.target_id.strip(),
        "classification": req.classification,
        "rationale": req.rationale,
        "created_at": now,
        "updated_at": now,
        "status": "active",
        "created_by": getattr(request.state, "user_id", "local"),
    }
    upsert_record(record)
    return record


def patch_decision_record(
    decision_id: str,
    req: PatchDecisionRequest,
    *,
    load_records: Callable[[], list[dict]],
    upsert_record: Callable[[dict], None],
) -> dict:
    decisions = load_records()
    for decision in decisions:
        if decision["id"] == decision_id:
            now = datetime.now(tz=timezone.utc).isoformat()
            if req.classification is not None:
                decision["classification"] = req.classification
            if req.rationale is not None:
                decision["rationale"] = req.rationale
            if req.label is not None:
                decision["label"] = req.label
            if req.status is not None:
                decision["status"] = req.status
            decision["updated_at"] = now
            upsert_record(decision)
            return decision
    raise HTTPException(status_code=404, detail=f"Decision {decision_id} not found.")


def _find_decision(decision_id: str, load_records: Callable[[], list[dict]]) -> dict:
    for decision in load_records():
        if decision["id"] == decision_id:
            return decision
    raise HTTPException(status_code=404, detail=f"Decision {decision_id} not found.")


def create_decision_proof_receipt(
    decision_id: str,
    req: CreateDecisionProofReceiptRequest,
    request: Request,
    *,
    load_records: Callable[[], list[dict]],
    upsert_record: Callable[[dict], None],
) -> dict:
    if not _is_sha256_digest(req.orientation_payload_digest):
        raise HTTPException(status_code=422, detail="orientation_payload_digest must be sha256:<64 lowercase hex characters>.")

    decision = _find_decision(decision_id, load_records)
    receipts = _validated_receipt_sequence(decision)
    if any(
        receipt["decision_receipt"]["orientation_payload_digest"]
        == req.orientation_payload_digest
        for receipt in receipts
    ):
        raise HTTPException(status_code=409, detail="orientation_payload_digest already has a proof receipt for this decision.")

    previous = receipts[-1] if receipts else None
    previous_receipt = previous["decision_receipt"] if previous else None
    revision_id = str(uuid.uuid4())
    receipt_id = str(uuid.uuid4())
    existing_identities = {
        value
        for envelope in receipts
        for value in (
            envelope["decision_receipt"]["revision_id"],
            envelope["decision_receipt"]["immutable_receipt_id"],
        )
    }
    if revision_id in existing_identities or receipt_id in existing_identities or revision_id == receipt_id:
        raise HTTPException(status_code=409, detail="Generated proof receipt identity collides with stored data.")
    receipt: dict[str, str | None] = {
        "contract_version": "decision-proof-receipt/1.0",
        "decision_id": str(decision["id"]),
        "revision_id": revision_id,
        "immutable_receipt_id": receipt_id,
        "recorded_actor_label": str(getattr(request.state, "user_id", "local")),
        "recorded_at": datetime.now(tz=timezone.utc).isoformat(),
        "choice": str(decision["label"]),
        "rationale": str(decision["rationale"]),
        "classification": str(decision["classification"]),
        "status": str(decision["status"]),
        "orientation_payload_digest": req.orientation_payload_digest,
        "prior_receipt_identity": previous_receipt["immutable_receipt_id"] if previous else None,
        "prior_receipt_digest": previous["decision_receipt_digest"] if previous else None,
    }
    try:
        digest = _receipt_digest(receipt)
    except ValueError as error:
        raise HTTPException(
            status_code=422, detail="Decision fields cannot form a canonical proof receipt."
        ) from error
    envelope = {"decision_receipt": receipt, "decision_receipt_digest": digest}
    decision["proof_receipts"] = [*receipts, envelope]
    upsert_record(decision)
    return envelope


def list_decision_proof_receipts(
    decision_id: str, *, load_records: Callable[[], list[dict]]
) -> list[dict]:
    return _validated_receipt_sequence(_find_decision(decision_id, load_records))


def get_decision_proof_receipt(
    decision_id: str, receipt_id: str, *, load_records: Callable[[], list[dict]]
) -> dict:
    for receipt in list_decision_proof_receipts(decision_id, load_records=load_records):
        if isinstance(receipt, dict) and receipt.get("decision_receipt", {}).get("immutable_receipt_id") == receipt_id:
            return receipt
    raise HTTPException(status_code=404, detail=f"Proof receipt {receipt_id} not found.")


def create_decisions_router(
    *,
    load_records: Callable[[], list[dict]],
    upsert_record: Callable[[dict], None],
    etag: Callable[[list | dict], str],
    track_device: Callable[[str], None],
) -> APIRouter:
    router = APIRouter()

    @router.get("/decisions")
    def list_decisions(request: Request):
        return list_decisions_response(
            request,
            load_records=load_records,
            etag=etag,
            track_device=track_device,
        )

    @router.post("/decisions", status_code=201)
    def create_decision(req: CreateDecisionRequest, request: Request) -> dict:
        return create_decision_record(req, request, upsert_record=upsert_record)

    @router.patch("/decisions/{decision_id}")
    def patch_decision(decision_id: str, req: PatchDecisionRequest) -> dict:
        return patch_decision_record(
            decision_id,
            req,
            load_records=load_records,
            upsert_record=upsert_record,
        )

    @router.post("/decisions/{decision_id}/proof-receipts", status_code=201)
    def create_proof_receipt(
        decision_id: str, req: CreateDecisionProofReceiptRequest, request: Request
    ) -> dict:
        return create_decision_proof_receipt(
            decision_id,
            req,
            request,
            load_records=load_records,
            upsert_record=upsert_record,
        )

    @router.get("/decisions/{decision_id}/proof-receipts")
    def list_proof_receipts(decision_id: str) -> list[dict]:
        return list_decision_proof_receipts(decision_id, load_records=load_records)

    @router.get("/decisions/{decision_id}/proof-receipts/{receipt_id}")
    def get_proof_receipt(decision_id: str, receipt_id: str) -> dict:
        return get_decision_proof_receipt(
            decision_id, receipt_id, load_records=load_records
        )

    return router
