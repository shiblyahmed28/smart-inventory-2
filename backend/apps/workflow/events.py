"""What the approval engine tells people (9.1). Both are private to the person they are about."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from django.utils import timezone

from core.notifications.registry import DefaultRule, EventContext, EventTypeDef, Text, register

from . import registry
from .models import ApprovalInstance, CustodyRecord, Requisition

VARIABLES = ("number", "document_type", "status", "comment", "organization_name", "recipient_name")


def _context(payload: Mapping[str, Any]) -> EventContext | None:
    instance = ApprovalInstance.objects.filter(
        pk=uuid.UUID(str(payload["instance_id"])), organization_id=uuid.UUID(str(payload["organization_id"]))
    ).first()
    if instance is None:
        return None
    kind = registry.get(instance.document_type)
    return EventContext(
        data={
            "number": instance.document_number,
            "document_type": kind.name_en if kind else instance.document_type,
            "status": instance.get_status_display(),
            "comment": str(payload.get("comment", "")),
        },
        subject_user_id=uuid.UUID(str(payload["user_id"])),
        warehouse_id=instance.warehouse_id,
        link=kind.link(instance.document_id) if kind else "",
    )


def _type(code: str, names: tuple[str, str], en: Text, bn: Text) -> EventTypeDef:
    return EventTypeDef(
        code=code,
        name_en=names[0],
        name_bn=names[1],
        build=_context,
        variables=VARIABLES,
        default_rule=DefaultRule(("IN_APP", "EMAIL"), {"event_user": True}),
        subject_only=True,
        templates={"en": en, "bn": bn},
    )


register(
    _type(
        "approval.requested",
        ("Approval requested", "অনুমোদন চাওয়া হয়েছে"),
        Text("Approval needed: {{ number }}", "{{ document_type }} {{ number }} is waiting for your approval."),
        Text("অনুমোদন প্রয়োজন: {{ number }}", "{{ document_type }} {{ number }} আপনার অনুমোদনের অপেক্ষায় আছে।"),
    ),
    _type(
        "approval.completed",
        ("Approval finished", "অনুমোদন সম্পন্ন"),
        Text("{{ status }}: {{ number }}", "{{ document_type }} {{ number }}: {{ status }}. {{ comment }}"),
        Text("{{ status }}: {{ number }}", "{{ document_type }} {{ number }}: {{ status }}। {{ comment }}"),
    ),
)


# ---------------------------------------------------------------- requisitions (9.3)
def _requisition(payload: Mapping[str, Any]) -> EventContext | None:
    requisition = (
        Requisition.objects.filter(
            pk=uuid.UUID(str(payload["requisition_id"])), organization_id=uuid.UUID(str(payload["organization_id"]))
        )
        .select_related("warehouse", "requester", "slot")
        .first()
    )
    if requisition is None:
        return None
    return EventContext(
        data={
            "code": str(payload.get("code", "")),
            "collection": (
                timezone.localtime(requisition.slot.starts_at).strftime("%d/%m/%Y %H:%M") if requisition.slot else ""
            ),
            "number": requisition.number,
            "warehouse": requisition.warehouse.code,
            "requester": requisition.requester.display_name,
            "comment": str(payload.get("comment", "")),
        },
        subject_user_id=requisition.requester_id,
        warehouse_id=requisition.warehouse_id,
        link=f"/requisitions/{requisition.pk}",
    )


def _requisition_type(
    code: str, names: tuple[str, str], rule: DefaultRule, en: Text, bn: Text, *, private: bool = False
) -> EventTypeDef:
    return EventTypeDef(
        code=code,
        name_en=names[0],
        name_bn=names[1],
        build=_requisition,
        variables=(
            "number",
            "warehouse",
            "requester",
            "comment",
            "collection",
            "organization_name",
            "recipient_name",
            *(("code",) if private else ()),
        ),
        default_rule=rule,
        subject_only=private,
        templates={"en": en, "bn": bn},
    )


register(
    _requisition_type(
        "requisition.submitted",
        ("Requisition submitted", "রিকুইজিশন জমা"),
        DefaultRule(("IN_APP",), {"warehouse_roles": ["STORE_INCHARGE"]}),
        Text("Requisition {{ number }}", "{{ requester }} submitted requisition {{ number }} to {{ warehouse }}."),
        Text("রিকুইজিশন {{ number }}", "{{ requester }} {{ warehouse }}-এ রিকুইজিশন {{ number }} জমা দিয়েছেন।"),
    ),
    _requisition_type(
        "requisition.approved",
        ("Requisition approved", "রিকুইজিশন অনুমোদিত"),
        DefaultRule(("IN_APP", "EMAIL"), {"event_user": True, "warehouse_roles": ["STORE_KEEPER"]}),
        Text("Approved: {{ number }}", "Requisition {{ number }} from {{ warehouse }} is approved. {{ comment }}"),
        Text("অনুমোদিত: {{ number }}", "{{ warehouse }}-এর রিকুইজিশন {{ number }} অনুমোদিত হয়েছে। {{ comment }}"),
    ),
    _requisition_type(
        "requisition.rejected",
        ("Requisition rejected", "রিকুইজিশন প্রত্যাখ্যাত"),
        DefaultRule(("IN_APP", "EMAIL"), {"event_user": True}),
        Text("Rejected: {{ number }}", "Requisition {{ number }} was rejected. {{ comment }}"),
        Text("প্রত্যাখ্যাত: {{ number }}", "রিকুইজিশন {{ number }} প্রত্যাখ্যাত হয়েছে। {{ comment }}"),
    ),
    _requisition_type(
        "requisition.issued",
        ("Requisition issued", "রিকুইজিশন ইস্যু"),
        DefaultRule(("IN_APP",), {"event_user": True}),
        Text("Issued: {{ number }}", "Items of requisition {{ number }} were issued at {{ warehouse }}."),
        Text("ইস্যু হয়েছে: {{ number }}", "রিকুইজিশন {{ number }}-এর পণ্য {{ warehouse }} থেকে ইস্যু হয়েছে।"),
    ),
    _requisition_type(
        "requisition.expired",
        ("Requisition expired", "রিকুইজিশনের মেয়াদ শেষ"),
        DefaultRule(("IN_APP", "EMAIL"), {"event_user": True, "warehouse_roles": ["STORE_INCHARGE"]}),
        Text("Expired: {{ number }}", "Requisition {{ number }} was not collected in time; its stock is released."),
        Text(
            "মেয়াদ শেষ: {{ number }}",
            "রিকুইজিশন {{ number }} সময়মতো সংগ্রহ হয়নি; ধরে রাখা মজুত ছেড়ে দেওয়া হয়েছে।",
        ),
    ),
    _requisition_type(
        "requisition.collection_reminder",
        ("Collection reminder", "সংগ্রহের অনুস্মারক"),
        DefaultRule(("IN_APP", "EMAIL"), {"event_user": True}),
        Text("Collect {{ number }}", "Collect requisition {{ number }} at {{ warehouse }} on {{ collection }}."),
        Text(
            "সংগ্রহ করুন: {{ number }}", "{{ collection }}-এ {{ warehouse }} থেকে রিকুইজিশন {{ number }} সংগ্রহ করুন।"
        ),
    ),
    _requisition_type(
        "requisition.handover_code",
        ("Handover code", "হস্তান্তর কোড"),
        DefaultRule(("IN_APP", "EMAIL"), {"event_user": True}),
        Text("Your handover code", "Code {{ code }} confirms that you received requisition {{ number }}."),
        Text("আপনার হস্তান্তর কোড", "রিকুইজিশন {{ number }} বুঝে পেয়েছেন নিশ্চিত করতে কোড: {{ code }}।"),
        private=True,
    ),
)


# ---------------------------------------------------------------- custody (9.6)
def _custody(payload: Mapping[str, Any]) -> EventContext | None:
    record = (
        CustodyRecord.objects.filter(
            pk=uuid.UUID(str(payload["record_id"])), organization_id=uuid.UUID(str(payload["organization_id"]))
        )
        .select_related("warehouse", "item", "party__user", "party__employee")
        .first()
    )
    if record is None:
        return None
    party = record.party
    holder = party.user_id or (party.employee.user_id if party.employee else None)
    return EventContext(
        data={
            "item": f"{record.item.code} {record.item.name_en}",
            "holder": party.display_name_en,
            "due": record.due_date.strftime("%d/%m/%Y") if record.due_date else "",
            "warehouse": record.warehouse.code,
        },
        subject_user_id=holder,
        warehouse_id=record.warehouse_id,
        link="/custody/mine",
    )


register(
    EventTypeDef(
        code="custody.overdue",
        name_en="Returnable item overdue",
        name_bn="ফেরতযোগ্য পণ্যের সময় পার",
        build=_custody,
        variables=("item", "holder", "due", "warehouse", "organization_name", "recipient_name"),
        default_rule=DefaultRule(("IN_APP", "EMAIL"), {"event_user": True, "warehouse_roles": ["STORE_INCHARGE"]}),
        templates={
            "en": Text("Overdue: {{ item }}", "{{ item }} held by {{ holder }} was due back on {{ due }}."),
            "bn": Text(
                "সময় পার: {{ item }}", "{{ holder }}-এর কাছে থাকা {{ item }} {{ due }} তারিখে ফেরত দেওয়ার কথা ছিল।"
            ),
        },
    )
)
