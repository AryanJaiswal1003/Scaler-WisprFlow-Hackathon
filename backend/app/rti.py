"""RTI portal handoff helpers. Opens an official portal; does not file on the citizen's behalf."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

_FIXTURE = Path(__file__).resolve().parents[2] / "datasets" / "civic-fixtures" / "rti-portal.json"

INFORMATION_SOUGHT_ITEMS = (
    "Please provide the current status of any work ordered for the issue described above.",
    "Please provide copies of inspection notes, work orders or completion records related to this issue, if any.",
    "Please state which office or department is responsible for the work, according to your records.",
    "If the matter was marked closed, please provide the basis for that closure and any supporting documents.",
)


@lru_cache(maxsize=1)
def _config() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def rti_capabilities() -> dict:
    profile_name = os.getenv("RTI_PORTAL_PROFILE") or _config()["default_profile"]
    profiles = _config()["profiles"]
    if profile_name not in profiles:
        profile_name = _config()["default_profile"]
    profile = profiles[profile_name]
    portal_url = os.getenv("RTI_PORTAL_URL") or profile["request_url"]
    return {
        "available": True,
        "profile": profile_name,
        "portal_label": profile["label"],
        "portal_url": portal_url,
        "jurisdiction": profile["jurisdiction"],
        "direct_submit": False,
        "agui": {
            "available": True,
            "agent_id": "rti_fill_agent",
            "endpoint_path": "/api/v1/agui/rti",
            "fills_form": True,
            "files_on_portal": False,
        },
        "limitations": [
            "NagarSuno prepares the wording and opens the official website.",
            "The CopilotKit AG-UI agent fills the RTI form fields from case records; it does not submit on the government portal.",
            "The citizen must complete identity, fee and submission steps on the government portal.",
            "Opening the portal is not proof that an RTI was filed.",
            "No government registration number is invented by NagarSuno.",
        ],
    }


def build_rti_packet(
    *,
    case_id: str,
    description: str,
    category: str | None,
    location: str | None,
    latitude: float | None,
    longitude: float | None,
    events: list[tuple[str, str, str]],
    tasks: list[tuple[str, str, str]],
    assessments: list[tuple[str, str]],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "case_id": case_id,
        "description": description,
        "category": category,
        "location": location,
        "latitude": latitude,
        "longitude": longitude,
        "events": [{"created_at": created_at, "kind": kind, "detail": detail} for created_at, kind, detail in events],
        "tasks": [{"agency": agency, "action": action, "status": status} for agency, action, status in tasks],
        "assessments": [{"outcome": outcome, "explanation": explanation} for outcome, explanation in assessments],
    }


def build_rti_form(*, packet: dict[str, Any], portal_label: str, portal_url: str) -> dict[str, Any]:
    case_id = str(packet.get("case_id") or "")
    category = packet.get("category")
    location = packet.get("location")
    description = str(packet.get("description") or "").strip()
    latitude = packet.get("latitude")
    longitude = packet.get("longitude")
    events = packet.get("events") or []
    tasks = packet.get("tasks") or []
    assessments = packet.get("assessments") or []
    agencies = sorted({str(item.get("agency")) for item in tasks if item.get("agency")})
    subject_parts = [part for part in ("RTI request", str(category) if category else None, str(location) if location else None) if part]
    information_sought = "\n".join(f"{index}. {item}" for index, item in enumerate(INFORMATION_SOUGHT_ITEMS, start=1))
    chronology = "\n".join(
        f"- {item.get('created_at')} | {item.get('kind')} | {item.get('detail')}" for item in events
    )
    task_lines = "\n".join(
        f"- {item.get('agency')} | {item.get('action')} | {item.get('status')}" for item in tasks
    )
    assessment_lines = "\n".join(
        f"- {item.get('outcome')}: {item.get('explanation')}" for item in assessments
    )
    coordinates = None
    if latitude is not None and longitude is not None:
        coordinates = f"{latitude}, {longitude}"
    application_text = build_rti_application(
        case_id=case_id,
        description=description,
        category=None if category is None else str(category),
        location=None if location is None else str(location),
        latitude=None if latitude is None else float(latitude),
        longitude=None if longitude is None else float(longitude),
        events=[(str(item.get("created_at")), str(item.get("kind")), str(item.get("detail"))) for item in events],
        tasks=[(str(item.get("agency")), str(item.get("action")), str(item.get("status"))) for item in tasks],
        assessments=[(str(item.get("outcome")), str(item.get("explanation"))) for item in assessments],
        portal_label=portal_label,
    )
    return {
        "case_reference": case_id,
        "subject": " — ".join(subject_parts),
        "place": location or "",
        "coordinates": coordinates or "",
        "category": category or "",
        "background": description,
        "public_authority": ", ".join(agencies),
        "information_sought": information_sought,
        "chronology": chronology,
        "department_tasks": task_lines,
        "resolution_notes": assessment_lines,
        "citizen_declaration": (
            "I am an Indian citizen. I request this information under the RTI Act, 2005. "
            "I understand that fee payment and final submission happen on the government portal, not inside NagarSuno."
        ),
        "application_text": application_text,
        "portal_url": portal_url,
        "portal_label": portal_label,
        "filed": False,
        "government_reference": None,
    }


def build_rti_application(*, case_id: str, description: str, category: str | None, location: str | None, latitude: float | None, longitude: float | None, events: list[tuple[str, str, str]], tasks: list[tuple[str, str, str]], assessments: list[tuple[str, str]], portal_label: str) -> str:
    lines = [
        "Application under the Right to Information Act, 2005",
        "",
        f"Prepared with NagarSuno for case {case_id}.",
        f"Intended portal: {portal_label}.",
        "This text is a citizen draft. It is not an official filing until submitted on the government portal.",
        "",
        "Subject matter",
        f"Category: {category or 'not recorded'}",
        f"Place described: {location or 'not recorded'}",
    ]
    if latitude is not None and longitude is not None:
        lines.append(f"Map point recorded in NagarSuno: {latitude}, {longitude}")
    lines.extend(["", "Complaint as recorded", description.strip(), "", "Information sought"])
    for index, item in enumerate(INFORMATION_SOUGHT_ITEMS, start=1):
        lines.append(f"{index}. {item}")
    if assessments:
        lines.extend(["", "Resolution notes already recorded in NagarSuno"])
        for outcome, explanation in assessments:
            lines.append(f"- {outcome}: {explanation}")
    if tasks:
        lines.extend(["", "Department tasks recorded in NagarSuno (demonstration routing)"])
        for agency, action, status in tasks:
            lines.append(f"- {agency} | {action} | {status}")
    if events:
        lines.extend(["", "Chronology recorded in NagarSuno"])
        for created_at, kind, detail in events:
            lines.append(f"- {created_at} | {kind} | {detail}")
    lines.extend(
        [
            "",
            "Citizen declaration",
            "I am an Indian citizen. I request this information under the RTI Act, 2005.",
            "I understand that fee payment and final submission happen on the government portal, not inside NagarSuno.",
        ]
    )
    return "\n".join(lines)
