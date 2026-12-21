"""Writes of the notifications app: rules, wording, SMTP settings, in-app read state, and the fan-out of one event."""

from __future__ import annotations

import html
import logging
import uuid
from collections.abc import Mapping
from dataclasses import asdict
from datetime import timedelta
from typing import Any, cast

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from core.accounts import selectors as account_selectors
from core.accounts.models import User
from core.audit import services as audit
from core.common.adapters import registry as adapters
from core.common.crypto import encrypt
from core.common.exceptions import (
    ConflictError,
    PermissionDeniedError,
    ServiceUnavailable,
    ValidationFailed,
)
from core.files import selectors as file_selectors
from core.organizations import selectors as organization_selectors
from core.organizations.models import Organization
from core.rbac import selectors as rbac_selectors

from . import registry, sandbox, selectors
from .adapters.email import EmailAdapter, EmailDeliveryError, OutgoingEmail, SmtpConfig
from .models import (
    Channel,
    DeliveryStatus,
    EmailConfiguration,
    Notification,
    NotificationDelivery,
    NotificationRule,
    NotificationTemplate,
)

logger = logging.getLogger(__name__)

RULES = "notifications.rule.manage"
EMAIL = "settings.email.manage"
MAX_ATTEMPTS = 4


def _invalid(field: str, en: str, bn: str, code: str = "invalid") -> ValidationFailed:
    return ValidationFailed(en, message_bn=bn, details=[{"field": field, "code": code, "message": en}])


def ensure_organization_wide(actor: User, organization: Organization, permission: str) -> None:
    """Rules, the delivery log and SMTP settings concern the whole organization: a unit-scoped grant is not enough."""
    if not rbac_selectors.effective_scope(actor, organization, permission).everything:
        raise PermissionDeniedError(
            "This needs an organization-wide role.",
            message_bn="এর জন্য পুরো প্রতিষ্ঠানব্যাপী ভূমিকা প্রয়োজন।",
            code="scope_too_narrow",
        )


# ---------------------------------------------------------------- rules
RULE_FIELDS = ("event_type", "name", "channels", "recipients", "throttle_minutes", "is_active")


def _definition(code: str) -> registry.EventTypeDef:
    definition = registry.get(code)
    if definition is None:
        raise _invalid("event_type", "Unknown event type.", "অজানা ঘটনার ধরন।")
    return definition


def _clean_recipients(
    organization: Organization, definition: registry.EventTypeDef, value: Mapping[str, Any]
) -> dict[str, Any]:
    def bad(en: str, bn: str) -> ValidationFailed:
        return _invalid("recipients", en, bn)

    unknown = set(value) - {"event_user", "roles", "warehouse_roles", "users", "emails"}
    if unknown:
        raise bad(f"Unknown recipient type: {sorted(unknown)[0]}.", "অজানা প্রাপকের ধরন।")
    clean: dict[str, Any] = {}
    if value.get("event_user"):
        clean["event_user"] = True
    for key in ("roles", "warehouse_roles", "users", "emails"):
        items = value.get(key) or []
        if not isinstance(items, list) or len(items) > 200 or not all(isinstance(i, str) for i in items):
            raise bad(f"`{key}` must be a list of text values.", "প্রাপকের তালিকা সঠিক নয়।")
        if items:
            clean[key] = sorted(set(items))
    if not clean:
        raise bad("Choose at least one recipient.", "অন্তত একজন প্রাপক বেছে নিন।")
    if definition.subject_only and set(clean) != {"event_user"}:
        raise bad(
            "This event is private: only the person it is about can receive it.",
            "এই ঘটনাটি ব্যক্তিগত: শুধু সংশ্লিষ্ট ব্যক্তিই এটি পেতে পারেন।",
        )
    codes = set(clean.get("roles", [])) | set(clean.get("warehouse_roles", []))
    if codes:
        known = set(rbac_selectors.roles(organization).filter(code__in=codes).values_list("code", flat=True))
        if codes - known:
            raise bad(f"Unknown role: {sorted(codes - known)[0]}.", "অজানা ভূমিকা।")
    if "users" in clean:
        try:
            ids = {uuid.UUID(i) for i in clean["users"]}
        except ValueError:
            raise bad("`users` must hold user ids.", "ব্যবহারকারীর আইডি সঠিক নয়।") from None
        if organization_selectors.active_member_ids(organization.pk, ids) != ids:
            raise bad("A listed user is not a member of the organization.", "তালিকার একজন এই প্রতিষ্ঠানের সদস্য নন।")
    for address in clean.get("emails", []):
        try:
            validate_email(address)
        except DjangoValidationError:
            raise bad(f"Not an e-mail address: {address[:100]}", "ইমেইল ঠিকানা সঠিক নয়।") from None
    return clean


def _clean_channels(value: list[str]) -> list[str]:
    if not value or any(channel not in Channel.values for channel in value):
        raise _invalid("channels", "Choose IN_APP, EMAIL or both.", "অ্যাপ, ইমেইল অথবা দুটোই বেছে নিন।")
    return sorted(set(value))


@transaction.atomic
def create_rule(actor: User, organization: Organization, data: Mapping[str, Any]) -> NotificationRule:
    ensure_organization_wide(actor, organization, RULES)
    definition = _definition(data["event_type"])
    rule = NotificationRule.objects.create(
        organization=organization,
        event_type=definition.code,
        name=data["name"],
        channels=_clean_channels(data["channels"]),
        recipients=_clean_recipients(organization, definition, data["recipients"]),
        throttle_minutes=data.get("throttle_minutes", 0),
        created_by=actor,
        updated_by=actor,
    )
    changes = audit.diff({}, audit.snapshot(rule, RULE_FIELDS))
    audit.record(actor, "notifications.rule.created", rule, changes)
    return rule


@transaction.atomic
def update_rule(actor: User, rule: NotificationRule, data: Mapping[str, Any]) -> NotificationRule:
    ensure_organization_wide(actor, rule.organization, RULES)
    before = audit.snapshot(rule, RULE_FIELDS)
    definition = _definition(rule.event_type)
    if "name" in data:
        rule.name = data["name"]
    if "channels" in data:
        rule.channels = _clean_channels(data["channels"])
    if "recipients" in data:
        rule.recipients = _clean_recipients(rule.organization, definition, data["recipients"])
    if "throttle_minutes" in data:
        rule.throttle_minutes = data["throttle_minutes"]
    rule.updated_by = actor
    rule.save()
    audit.record(actor, "notifications.rule.updated", rule, audit.diff(before, audit.snapshot(rule, RULE_FIELDS)))
    return rule


@transaction.atomic
def set_rule_active(actor: User, rule: NotificationRule, active: bool) -> NotificationRule:
    ensure_organization_wide(actor, rule.organization, RULES)
    before = {"is_active": rule.is_active}
    rule.updated_by = actor
    if active:
        rule.is_active, rule.deactivated_at, rule.deactivated_by = True, None, None
        rule.save()
    else:
        rule.deactivate(actor)
    action = "notifications.rule.activated" if active else "notifications.rule.deactivated"
    audit.record(actor, action, rule, audit.diff(before, {"is_active": active}))
    return rule


@transaction.atomic
def ensure_default_rules(organization: Organization) -> int:
    """One rule per event type that the organization has never had a rule for. Returns how many were created."""
    existing = set(NotificationRule.objects.for_org(organization).values_list("event_type", flat=True))
    created = 0
    for definition in registry.all_types():
        if definition.code in existing:
            continue
        rule = NotificationRule.objects.create(
            organization=organization,
            event_type=definition.code,
            name=definition.name_en,
            channels=list(definition.default_rule.channels),
            recipients=dict(definition.default_rule.recipients),
            is_active=definition.default_rule.enabled,
        )
        audit.record(None, "notifications.rule.created", rule, audit.diff({}, audit.snapshot(rule, RULE_FIELDS)))
        created += 1
    return created


# ---------------------------------------------------------------- wording overrides
TEMPLATE_FIELDS = ("event_type", "channel", "language", "subject", "body", "is_active")


def _check_wording(data: Mapping[str, Any]) -> None:
    for field in ("subject", "body"):
        if field in data:
            problem = sandbox.check(data[field])
            if problem:
                raise _invalid(field, f"The template cannot be used: {problem}", "টেমপ্লেটটি ব্যবহার করা যাবে না।")


@transaction.atomic
def create_template(actor: User, organization: Organization, data: Mapping[str, Any]) -> NotificationTemplate:
    ensure_organization_wide(actor, organization, RULES)
    definition = _definition(data["event_type"])
    _check_wording(data)
    target = {"event_type": definition.code, "channel": data["channel"], "language": data["language"]}
    template = NotificationTemplate.objects.for_org(organization).select_for_update().filter(**target).first()
    if template is not None and template.is_active:
        raise ConflictError("This wording is already overridden.", message_bn="এই লেখাটি ইতিমধ্যে পরিবর্তন করা আছে।")
    before: dict[str, Any] = {}
    if template is None:
        template = NotificationTemplate(organization=organization, created_by=actor, **target)
    else:
        before = audit.snapshot(template, TEMPLATE_FIELDS)
        template.is_active, template.deactivated_at, template.deactivated_by = True, None, None
    template.subject, template.body, template.updated_by = data["subject"], data["body"], actor
    template.save()
    changes = audit.diff(before, audit.snapshot(template, TEMPLATE_FIELDS))
    audit.record(actor, "notifications.template.created", template, changes)
    return template


@transaction.atomic
def update_template(actor: User, template: NotificationTemplate, data: Mapping[str, Any]) -> NotificationTemplate:
    ensure_organization_wide(actor, template.organization, RULES)
    _check_wording(data)
    before = audit.snapshot(template, TEMPLATE_FIELDS)
    for field in ("subject", "body"):
        if field in data:
            setattr(template, field, data[field])
    template.updated_by = actor
    template.save()
    changes = audit.diff(before, audit.snapshot(template, TEMPLATE_FIELDS))
    audit.record(actor, "notifications.template.updated", template, changes)
    return template


def preview_template(actor: User, organization: Organization, data: Mapping[str, Any]) -> dict[str, str]:
    """How this wording would read, with every variable shown as `[its_name]`. Nothing is stored or sent."""
    ensure_organization_wide(actor, organization, RULES)
    definition = _definition(data["event_type"])
    _check_wording(data)
    sample: dict[str, Any] = {name: f"[{name}]" for name in definition.variables}
    subject, body, _ = _render(registry.Text(data["subject"], data["body"]), sample)
    return {"subject": subject, "body": body}


@transaction.atomic
def remove_template(actor: User, template: NotificationTemplate) -> None:
    ensure_organization_wide(actor, template.organization, RULES)
    template.updated_by = actor
    template.deactivate(actor)
    audit.record(
        actor, "notifications.template.deactivated", template, audit.diff({"is_active": True}, {"is_active": False})
    )


# ---------------------------------------------------------------- in-app
def mark_read(notification: Notification) -> Notification:
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at", "updated_at"])
    return notification


def mark_all_read(organization: Organization, user: User) -> int:
    now = timezone.now()
    return selectors.of_user(organization, user).filter(read_at__isnull=True).update(read_at=now, updated_at=now)


# ---------------------------------------------------------------- SMTP settings
EMAIL_FIELDS = (
    "host", "port", "security", "username", "from_email", "from_name", "reply_to", "admin_bcc", "timeout", "is_active",
)  # fmt: skip
# Changing any of these points the stored password at another server or account.
PASSWORD_BOUND_FIELDS = ("host", "port", "security", "username")


def environment_config() -> SmtpConfig:
    env = settings.SMTP_FALLBACK
    return SmtpConfig(
        host=env["host"],
        port=env["port"],
        security=env["security"],
        username=env["username"],
        password=env["password"],
        from_email=env["from_email"],
        admin_bcc=env["admin_bcc"],
        timeout=env["timeout"],
    )


def smtp_config(organization_id: uuid.UUID) -> SmtpConfig:
    """The organization's own active SMTP settings, otherwise the environment's."""
    row = EmailConfiguration.objects.filter(organization_id=organization_id, is_active=True).first()
    if row is None:
        return environment_config()
    return SmtpConfig(
        host=row.host,
        port=row.port,
        security=row.security,
        username=row.username,
        password=row.password or "",
        from_email=row.from_email,
        from_name=row.from_name,
        reply_to=row.reply_to,
        admin_bcc=row.admin_bcc or settings.SMTP_FALLBACK["admin_bcc"],
        timeout=row.timeout,
    )


def email_configuration(organization: Organization) -> dict[str, Any]:
    """The organization's SMTP settings as the API shows them: never the password, only whether there is one."""
    row = EmailConfiguration.objects.for_org(organization).defer("password").first()
    if row is None:
        return {"configured": False, "has_password": False}
    has_password = EmailConfiguration.objects.filter(pk=row.pk, password__isnull=False).exists()
    shown = {name: getattr(row, name) for name in EMAIL_FIELDS}
    return {
        "configured": True,
        "has_password": has_password,
        **shown,
        "last_test_at": row.last_test_at,
        "last_test_status": row.last_test_status,
    }


@transaction.atomic
def save_email_configuration(actor: User, organization: Organization, data: Mapping[str, Any]) -> None:
    """Create or replace the organization's SMTP settings. `password` left out keeps the stored one, `""` removes it."""
    ensure_organization_wide(actor, organization, EMAIL)
    queryset = EmailConfiguration.objects.for_org(organization).defer("password")
    row = queryset.select_for_update().first()
    password = data.get("password")
    if password:
        try:
            encrypt("probe")
        except ImproperlyConfigured:
            raise ServiceUnavailable(
                "The password cannot be stored: FIELD_ENCRYPTION_KEY is not configured on the server.",
                message_bn="পাসওয়ার্ড সংরক্ষণ করা যাচ্ছে না: সার্ভারে FIELD_ENCRYPTION_KEY সেট করা নেই।",
            ) from None

    values = {name: data[name] for name in EMAIL_FIELDS if name in data}
    changes: dict[str, Any]
    if row is None:
        row = EmailConfiguration.objects.create(
            organization=organization, password=password or None, created_by=actor, updated_by=actor, **values
        )
        changes = audit.diff({}, audit.snapshot(row, EMAIL_FIELDS))
    else:
        before = audit.snapshot(row, EMAIL_FIELDS)
        moved = any(name in values and values[name] != getattr(row, name) for name in PASSWORD_BOUND_FIELDS)
        has_password = EmailConfiguration.objects.filter(pk=row.pk, password__isnull=False).exists()
        if moved and has_password and password is None:
            raise _invalid(
                "password",
                "Enter the password again: the server or account it is for has changed.",
                "পাসওয়ার্ডটি আবার দিন: যে সার্ভার বা অ্যাকাউন্টের জন্য এটি ছিল, তা বদলেছে।",
                "required",
            )
        columns: dict[str, Any] = {**values, "updated_by": actor, "updated_at": timezone.now()}
        if password is not None:
            columns["password"] = password or None
        EmailConfiguration.objects.filter(pk=row.pk).update(**columns)
        row.refresh_from_db(fields=list(EMAIL_FIELDS))
        changes = audit.diff(before, audit.snapshot(row, EMAIL_FIELDS))
    if password is not None:
        # not named "password…": the audit masks every such key, and the entry must say a new one was stored
        changes = {**changes, "smtp_login_replaced": True}
    audit.record(actor, "notifications.email_config.saved", row, changes)


def send_test_email(actor: User, organization: Organization, to: str) -> dict[str, Any]:
    """Send a short message with the settings real notifications would use, and say whether it was accepted."""
    ensure_organization_wide(actor, organization, EMAIL)
    address = to or actor.email
    if not address:
        raise _invalid(
            "to", "Enter the address to send the test to.", "পরীক্ষার ইমেইল কোথায় যাবে তা লিখুন।", "required"
        )
    config = smtp_config(organization.pk)
    text = "This is a test message from Smart Inventory.\nস্মার্ট ইনভেন্টরি থেকে পাঠানো একটি পরীক্ষামূলক বার্তা।"
    message = OutgoingEmail(
        to=address,
        subject="Smart Inventory: test e-mail",
        text=text,
        html=html.escape(text).replace("\n", "<br>"),
        bcc=config.admin_bcc,
    )
    result: dict[str, Any] = {"sent": True, "error": ""}
    try:
        _adapter().send(config, message)
    except EmailDeliveryError as exc:
        result = {"sent": False, "error": exc.reason}
    with transaction.atomic():
        EmailConfiguration.objects.for_org(organization).filter(is_active=True).update(
            last_test_at=timezone.now(), last_test_status="SENT" if result["sent"] else "FAILED"
        )
        audit.record(actor, "notifications.email_config.tested", organization, result, organization=organization)
    return result


def _adapter() -> EmailAdapter:
    return cast(EmailAdapter, adapters.get("email"))


# ---------------------------------------------------------------- fan-out and delivery
def _wording(
    organization_id: uuid.UUID, definition: registry.EventTypeDef, channel: str, language: str
) -> registry.Text:
    own = NotificationTemplate.objects.filter(
        organization_id=organization_id, event_type=definition.code, channel=channel, language=language, is_active=True
    ).first()
    if own is not None:
        return registry.Text(own.subject, own.body)
    return definition.templates.get(language) or definition.templates["en"]


def _render(text: registry.Text, data: dict[str, Any]) -> tuple[str, str, str]:
    """(subject, plain body, HTML body). The HTML is autoescaped; subject and plain body are text, not markup."""
    subject = " ".join(html.unescape(sandbox.render(text.subject, data)).split())[:300]
    escaped = sandbox.render(text.body, data)
    return subject, html.unescape(escaped), escaped.replace("\n", "<br>")


def _throttled(rule: NotificationRule, model: Any, **recipient: Any) -> bool:
    if not rule.throttle_minutes:
        return False
    since = timezone.now() - timedelta(minutes=rule.throttle_minutes)
    earlier = model.objects.filter(rule=rule, created_at__gte=since, **recipient)
    if model is NotificationDelivery:
        earlier = earlier.exclude(status=DeliveryStatus.SKIPPED)
    return bool(earlier.exists())


def fan_out(code: str, event_id: uuid.UUID, payload: Mapping[str, Any]) -> list[uuid.UUID]:
    """Turn one domain event into in-app notifications and queued e-mail deliveries.

    Returns the ids of the deliveries that still have to be sent. Running it again for the same `event_id` creates
    nothing new, and a person matched by several rules gets one message per channel.
    """
    definition = registry.get(code)
    organization = organization_selectors.organization_by_id(payload["organization_id"])
    if definition is None or organization is None or not organization.is_active:
        return []
    context = definition.build(payload)
    if context is None:
        return []

    with transaction.atomic():
        for rule in selectors.rules(organization).filter(event_type=code, is_active=True):
            people, addresses = selectors.recipients(rule, definition, context)
            languages = account_selectors.languages_of([user.pk for user in people])
            targets: list[tuple[User | None, str, str]] = [
                (user, user.email, languages.get(user.pk) or organization.default_language) for user in people
            ]
            targets += [(None, address, organization.default_language) for address in addresses]
            for user, address, language in targets:
                by_mail = bool(address) and Channel.EMAIL in rule.channels
                skipped = by_mail and _throttled(rule, NotificationDelivery, recipient=address.lower())
                files: list[registry.Attached] = []
                if definition.attachments is not None:
                    send = by_mail and not skipped
                    found = definition.attachments(payload, user, language, send) if user is not None else None
                    if found is None:  # nothing here that this person may see
                        continue
                    files = found
                data = {
                    **context.data,
                    "organization_name": (organization.name_bn if language == "bn" else "") or organization.name_en,
                    "recipient_name": (user.display_name or user.username) if user else "",
                }
                in_app = user is not None and Channel.IN_APP in rule.channels
                if user is not None and in_app and not _throttled(rule, Notification, user=user):
                    wording = _wording(organization.pk, definition, Channel.IN_APP, language)
                    subject, body, _ = _render(wording, data)
                    Notification.objects.get_or_create(
                        event_id=event_id,
                        user=user,
                        defaults={
                            "organization": organization,
                            "rule": rule,
                            "event_type": code,
                            "title": subject,
                            "body": body,
                            "link": context.link,
                        },
                    )
                if by_mail:
                    subject, text, markup = _render(
                        _wording(organization.pk, definition, Channel.EMAIL, language), data
                    )
                    NotificationDelivery.objects.get_or_create(
                        event_id=event_id,
                        channel=Channel.EMAIL,
                        recipient=address.lower(),
                        defaults={
                            "organization": organization,
                            "rule": rule,
                            "event_type": code,
                            "subject": subject,
                            "body_text": text,
                            "body_html": markup,
                            "attachments": [asdict(x) for x in files],
                            "status": DeliveryStatus.SKIPPED if skipped else DeliveryStatus.QUEUED,
                        },
                    )
    return list(
        NotificationDelivery.objects.filter(event_id=event_id, status=DeliveryStatus.QUEUED).values_list(
            "id", flat=True
        )
    )


def _read(attached: Mapping[str, str]) -> tuple[str, str, bytes]:
    with file_selectors.storage().open(attached["key"]) as handle:
        return attached["name"], attached["content_type"], handle.read()


def attempt_delivery(delivery_id: uuid.UUID) -> bool:
    """Try to send one queued e-mail. Returns True if it failed and should be tried again later."""
    with transaction.atomic():
        delivery = (
            NotificationDelivery.objects.select_for_update()
            .filter(pk=delivery_id, status=DeliveryStatus.QUEUED)
            .first()
        )
        if delivery is None:  # already sent, failed for good, or being sent by nobody any more
            return False
        definition = registry.get(delivery.event_type)
        delivery.attempts += 1
        try:
            config = smtp_config(delivery.organization_id)
            message = OutgoingEmail(
                to=delivery.recipient,
                subject=delivery.subject,
                text=delivery.body_text,
                html=delivery.body_html,
                bcc=config.admin_bcc if definition is not None and definition.admin_bcc else "",
                attachments=tuple(_read(x) for x in delivery.attachments),
            )
            delivery.provider_message_id = _adapter().send(config, message)[:300]
        except Exception as exc:  # whatever breaks counts as an attempt: nothing stays queued for ever
            if isinstance(exc, OSError):
                delivery.error = "attachment_unreadable"
            elif isinstance(exc, EmailDeliveryError):
                delivery.error = exc.reason
            elif isinstance(exc, ImproperlyConfigured):
                delivery.error = "not_configured"
            else:
                delivery.error = "unexpected"
                logger.exception("notification e-mail broke", extra={"delivery_id": str(delivery.pk)})
            if delivery.attempts >= MAX_ATTEMPTS:
                delivery.status = DeliveryStatus.FAILED
            logger.warning(
                "notification e-mail not delivered",
                extra={"delivery_id": str(delivery.pk), "attempt": delivery.attempts, "reason": delivery.error},
            )
        else:
            delivery.status = DeliveryStatus.SENT
            delivery.sent_at = timezone.now()
            delivery.error = ""
        delivery.save()
        return bool(delivery.status == DeliveryStatus.QUEUED)
