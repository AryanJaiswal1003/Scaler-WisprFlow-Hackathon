import os

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .embeddings import EmbeddingUnavailable, content_hash, cosine_similarity, embed_image, embed_text
from .foundry import FoundryUnavailable, describe_photo, pick_same, same_report_ready, vision_model
from .geo import distance_m
from .issue_links import nearby_candidates
from .models import Case, Draft, EmbeddingRecord, Evidence, Issue, PhotoDescription, User
from .storage_service import StorageUnavailable, asset_descriptor, read_descriptor
from .vision import image_evidence


SEMANTIC_LIMITATIONS = [
    "Semantic candidates are suggestions for citizen review, not automatic links.",
    "Reports are not merged unless a person confirms an issue link.",
    "Only records the caller can already read are considered.",
    "Private text or images are sent to Azure only with current consent.",
]


def same_report_radius_m() -> float:
    """How close an earlier report must be to count as possibly the same problem."""
    return float(os.getenv("SAME_REPORT_RADIUS_M", "150"))


def same_photo_threshold() -> float:
    """Image-fingerprint cosine similarity at which two photos are treated as the same problem.

    A starting value; calibrate it with real photo pairs from the field.
    """
    return float(os.getenv("SAME_REPORT_PHOTO_SIMILARITY", "0.85"))


def same_report_confidence() -> float:
    """How sure the Foundry text model must be before the citizen is asked about a match."""
    return float(os.getenv("SAME_REPORT_MODEL_CONFIDENCE", "0.75"))


# Earlier reports shown to the text model at once, closest first.
SAME_REPORT_CANDIDATES = 5


def same_words_threshold() -> float:
    return float(os.getenv("SAME_REPORT_TEXT_SIMILARITY", "0.9"))


def _text_for(category: str | None, description: str, location: str | None) -> str:
    return "\n".join(part for part in (category, description, location) if part)


def _vector(record: EmbeddingRecord) -> list[float] | None:
    if not isinstance(record.vector, list):
        return None
    values: list[float] = []
    for item in record.vector:
        if not isinstance(item, (int, float)):
            return None
        values.append(float(item))
    return values or None


def _store_embedding(db: Session, *, owner_id: str, source_type: str, source_id: str, modality: str, payload_hash: str, provider: str, model: str, vector: list[float]) -> EmbeddingRecord:
    existing = db.scalar(
        select(EmbeddingRecord).where(
            EmbeddingRecord.source_type == source_type,
            EmbeddingRecord.source_id == source_id,
            EmbeddingRecord.modality == modality,
            EmbeddingRecord.provider == provider,
            EmbeddingRecord.model == model,
            EmbeddingRecord.content_hash == payload_hash,
        )
    )
    if existing:
        return existing
    record = EmbeddingRecord(owner_id=owner_id, source_type=source_type, source_id=source_id, modality=modality, provider=provider, model=model, content_hash=payload_hash, vector=vector)
    db.add(record)
    db.flush()
    return record


def _latest_embedding(db: Session, *, source_type: str, source_id: str, modality: str) -> EmbeddingRecord | None:
    return db.scalar(
        select(EmbeddingRecord)
        .where(EmbeddingRecord.source_type == source_type, EmbeddingRecord.source_id == source_id, EmbeddingRecord.modality == modality)
        .order_by(EmbeddingRecord.created_at.desc(), EmbeddingRecord.id.desc())
        .limit(1)
    )


def draft_text_embedding(db: Session, draft: Draft) -> EmbeddingRecord:
    text = _text_for(draft.category, draft.description, draft.location)
    payload_hash = content_hash(text)
    current = _latest_embedding(db, source_type="draft", source_id=draft.id, modality="text")
    if current and current.content_hash == payload_hash:
        return current
    result = embed_text(text)
    return _store_embedding(db, owner_id=draft.owner_id, source_type="draft", source_id=draft.id, modality="text", payload_hash=payload_hash, provider=result.provider, model=result.model, vector=result.vector)


def case_text_embedding(db: Session, case: Case, issue: Issue) -> EmbeddingRecord:
    text = _text_for(issue.category, case.description, issue.location)
    payload_hash = content_hash(text)
    current = _latest_embedding(db, source_type="case", source_id=case.id, modality="text")
    if current and current.content_hash == payload_hash:
        return current
    result = embed_text(text)
    return _store_embedding(db, owner_id=case.owner_id, source_type="case", source_id=case.id, modality="text", payload_hash=payload_hash, provider=result.provider, model=result.model, vector=result.vector)


def evidence_image_embedding(db: Session, evidence: Evidence, *, allow_provider_call: bool) -> EmbeddingRecord | None:
    if not image_evidence(evidence.media_type):
        return None
    payload_hash = evidence.sha256
    current = _latest_embedding(db, source_type="evidence", source_id=evidence.id, modality="image")
    if current and current.content_hash == payload_hash:
        return current
    if not allow_provider_call:
        return None
    media_type = evidence.media_type
    descriptor = asset_descriptor(db, evidence)
    image = read_descriptor(descriptor)
    result = embed_image(image, media_type)
    return _store_embedding(db, owner_id=evidence.owner_id, source_type="evidence", source_id=evidence.id, modality="image", payload_hash=payload_hash, provider=result.provider, model=result.model, vector=result.vector)


def _visible_cases(db: Session, user: User) -> list[tuple[Case, Issue]]:
    statement = (
        select(Case, Issue)
        .join(Issue, Case.issue_id == Issue.id)
        .where(or_(Case.owner_id == user.id, Issue.public_issue.is_(True)), Case.lifecycle_status.not_in(("CLOSED", "CANCELLED")))
        .order_by(Case.created_at.desc(), Case.id.desc())
        .limit(200)
    )
    return list(db.execute(statement).all())


def _score(left: EmbeddingRecord, right: EmbeddingRecord) -> float | None:
    left_vector = _vector(left)
    right_vector = _vector(right)
    if left_vector is None or right_vector is None:
        return None
    try:
        return cosine_similarity(left_vector, right_vector)
    except ValueError:
        return None


def related_with_semantics(db: Session, user: User, draft: Draft, radius_m: int, *, text_allowed: bool, image_allowed: bool) -> dict:
    base = nearby_candidates(db, user, draft.latitude, draft.longitude, radius_m, draft.category)
    candidates: dict[str, dict] = {item["issue_id"]: dict(item) for item in base["candidates"]}
    limitations = list(dict.fromkeys([*base["limitations"], *SEMANTIC_LIMITATIONS]))
    semantic_available = False
    provider_errors: list[str] = []

    text_anchor: EmbeddingRecord | None = None
    if text_allowed:
        try:
            text_anchor = draft_text_embedding(db, draft)
            semantic_available = True
        except EmbeddingUnavailable as exc:
            provider_errors.append(str(exc))

    image_anchors: list[EmbeddingRecord] = []
    if image_allowed:
        draft_images = db.scalars(select(Evidence).where(Evidence.draft_id == draft.id, Evidence.owner_id == user.id)).all()
        for evidence in draft_images:
            try:
                record = evidence_image_embedding(db, evidence, allow_provider_call=True)
            except (EmbeddingUnavailable, StorageUnavailable) as exc:
                provider_errors.append(str(exc))
                continue
            if record:
                image_anchors.append(record)
                semantic_available = True

    same: tuple[float, int, dict] | None = None
    for case, issue in _visible_cases(db, user):
        if case.draft_id == draft.id:
            continue
        own = case.owner_id == user.id
        text_scores: list[float] = []
        image_scores: list[float] = []
        if text_anchor:
            target = case_text_embedding(db, case, issue) if own else _latest_embedding(db, source_type="case", source_id=case.id, modality="text")
            if target:
                score = _score(text_anchor, target)
                if score is not None:
                    text_scores.append(score)
        if image_anchors:
            # Your own photos may be fingerprinted now. Another person's photos are compared
            # only through fingerprints stored when they checked their own report with consent;
            # their photos are never sent anywhere on your behalf.
            for evidence in db.scalars(select(Evidence).where(Evidence.draft_id == case.draft_id, Evidence.owner_id == case.owner_id)).all():
                try:
                    target = evidence_image_embedding(db, evidence, allow_provider_call=True) if own else _latest_embedding(db, source_type="evidence", source_id=evidence.id, modality="image")
                except (EmbeddingUnavailable, StorageUnavailable) as exc:
                    provider_errors.append(str(exc))
                    continue
                if not target:
                    continue
                for anchor in image_anchors:
                    score = _score(anchor, target)
                    if score is not None:
                        image_scores.append(score)
        same = _closer_same_report(same, draft, case, issue, own, image_scores, text_scores)
        semantic_scores = [*text_scores, *image_scores] if own else text_scores
        if not semantic_scores:
            continue
        best = max(semantic_scores)
        item = candidates.get(issue.id, {"issue_id": issue.id, "category": issue.category, "relationship": "semantic_candidate", "distance_band_m": None, "explanation": "Azure embedding similarity candidate; relationship is not established.", "location_uncertainty_m": issue.location_uncertainty_m if case.owner_id == user.id else max(issue.location_uncertainty_m or 0, 1000), "location_precision": "reported" if case.owner_id == user.id else "coarse_grid"})
        item["semantic_score"] = round(best, 6)
        item["semantic_provider"] = "azure"
        item["relationship"] = "semantic_candidate" if item.get("relationship") == "nearby_candidate" else item.get("relationship", "semantic_candidate")
        candidates[issue.id] = item

    ranked = sorted(candidates.values(), key=lambda item: (item.get("semantic_score") is not None, item.get("semantic_score") or 0, -(item.get("distance_band_m") or 0)), reverse=True)
    if provider_errors:
        limitations.extend(sorted(set(provider_errors)))
    base["candidates"] = ranked[:50]
    base["truncated"] = bool(base.get("truncated")) or len(ranked) > 50
    base["limitations"] = list(dict.fromkeys(limitations))
    base["semantic"] = {"available": semantic_available, "text_allowed": text_allowed, "image_allowed": image_allowed, "provider": "azure"}
    if same_report_ready():
        # Foundry path: photo descriptions plus a text model's judgement replace the fingerprints.
        same_errors: list[str] = []
        likely = foundry_likely_same(db, user, draft, same_errors) if text_allowed and image_allowed else None
        if same_errors:
            base["limitations"] = list(dict.fromkeys([*base["limitations"], *same_errors]))
        base["likely_same"] = likely
    else:
        base["likely_same"] = same[2] if same else None
    db.commit()
    return base


def _closer_same_report(current: tuple[float, int, dict] | None, draft: Draft, case: Case, issue: Issue, own: bool, image_scores: list[float], text_scores: list[float]) -> tuple[float, int, dict] | None:
    """Keep the best earlier report that is probably the same problem as this draft.

    It must be the same kind of problem, still open, close by (measured on the exact
    points on the server; another person's point is never returned), and its photo
    (or, without photos, its words) must look alike. A photo match outranks a words match.
    """
    if issue.category != draft.category or None in (issue.latitude, issue.longitude, draft.latitude, draft.longitude):
        return current
    if distance_m(draft.latitude, draft.longitude, issue.latitude, issue.longitude) > same_report_radius_m():
        return current
    photo = max(image_scores, default=None)
    words = max(text_scores, default=None)
    if photo is not None and photo >= same_photo_threshold():
        rank, score, match = 1, photo, "photo"
    elif photo is None and words is not None and words >= same_words_threshold():
        rank, score, match = 0, words, "words"
    else:
        return current
    if current and (current[1], current[0]) >= (rank, score):
        return current
    return score, rank, {"issue_id": issue.id, "category": issue.category, "reported_at": case.created_at, "match": match, "yours": own}


def _photo_description(db: Session, evidence: Evidence, *, allow_provider_call: bool) -> str | None:
    """The stored description of a photo, written now only when the caller may send the photo out."""
    model = vision_model()
    stored = db.scalar(select(PhotoDescription).where(PhotoDescription.evidence_id == evidence.id, PhotoDescription.model == model, PhotoDescription.content_hash == evidence.sha256))
    if stored:
        return stored.description
    if not allow_provider_call:
        return None
    text = describe_photo(read_descriptor(asset_descriptor(db, evidence)), evidence.media_type)[:2000]
    db.add(PhotoDescription(evidence_id=evidence.id, owner_id=evidence.owner_id, content_hash=evidence.sha256, provider="azure_foundry", model=model or "", description=text))
    db.flush()
    return text


def _photo_descriptions(db: Session, draft_id: str, owner_id: str, *, allow_provider_call: bool) -> list[str]:
    photos = db.scalars(select(Evidence).where(Evidence.draft_id == draft_id, Evidence.owner_id == owner_id).order_by(Evidence.created_at, Evidence.id)).all()
    return [text for evidence in photos if image_evidence(evidence.media_type) and (text := _photo_description(db, evidence, allow_provider_call=allow_provider_call))]


def foundry_likely_same(db: Session, user: User, draft: Draft, errors: list[str]) -> dict | None:
    """Ask the Foundry text model whether this draft is the same problem as an earlier report nearby.

    Called only with the caller's image and language-model consent. The caller's own photos
    may be described now. Another citizen's report is shown to the model only as its kind and
    the photo descriptions stored with that citizen's consent: never their words, place or photo.
    """
    if draft.latitude is None or draft.longitude is None:
        return None
    try:
        new_photos = _photo_descriptions(db, draft.id, user.id, allow_provider_call=True)
        # With a photo, decide on what the photos show: typed words like "water collects in it"
        # fit most potholes and made a different pothole look like a match in a live check.
        new: dict = {"kind": draft.category, "photos": new_photos} if new_photos else {"kind": draft.category, "words": draft.description}
        nearby = []
        for case, issue in _visible_cases(db, user):
            if case.draft_id == draft.id or issue.category != draft.category or issue.latitude is None or issue.longitude is None:
                continue
            distance = distance_m(draft.latitude, draft.longitude, issue.latitude, issue.longitude)
            if distance <= same_report_radius_m():
                nearby.append((distance, case, issue))
        nearby.sort(key=lambda row: row[0])
        offered: list[tuple[dict, Case, Issue, bool, bool]] = []
        for _, case, issue in nearby:
            own = case.owner_id == user.id
            photos = _photo_descriptions(db, case.draft_id, case.owner_id, allow_provider_call=own)
            item: dict = {"n": len(offered) + 1, "kind": issue.category}
            if photos:
                item["photos"] = photos
            if own and not (photos and new_photos):
                item["words"] = case.description
            if not photos and not own:
                continue
            offered.append((item, case, issue, own, bool(photos)))
            if len(offered) >= SAME_REPORT_CANDIDATES:
                break
        if not offered:
            return None
        number, confidence = pick_same(new, [entry[0] for entry in offered])
    except (FoundryUnavailable, StorageUnavailable) as exc:
        errors.append(str(exc))
        return None
    if number is None or confidence < same_report_confidence():
        return None
    _, case, issue, own, had_photos = offered[number - 1]
    return {"issue_id": issue.id, "category": issue.category, "reported_at": case.created_at, "match": "photo" if had_photos and new_photos else "words", "yours": own}
