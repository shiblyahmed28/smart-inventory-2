from rest_framework import serializers

from core.common.api.fields import UTCDateTimeField

from ..models import Employee, UserPreferences


class MeSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    username = serializers.CharField()
    email = serializers.CharField(allow_blank=True)
    display_name = serializers.CharField(allow_blank=True)
    is_active = serializers.BooleanField()
    is_super_admin = serializers.BooleanField()
    last_login_at = UTCDateTimeField(allow_null=True)
    profile = serializers.DictField(help_text="designation, phone, photo_path, org_unit.")
    preferences = serializers.DictField(help_text="Own preferences; PATCH /me/preferences/ changes them.")
    organizations = serializers.ListField(child=serializers.DictField(), help_text="Memberships (1.1).")
    permissions = serializers.ListField(
        child=serializers.DictField(),
        help_text="Effective permissions in `permissions_organization`: code, names, is_sensitive, everything, "
        "org_unit_ids, warehouse_ids (the scope).",
    )
    permissions_organization = serializers.UUIDField(allow_null=True)


class PreferencesSerializer(serializers.Serializer):
    """The caller's own preferences. Every field is optional on PATCH."""

    language = serializers.ChoiceField(choices=UserPreferences.LANGUAGES, required=False)
    theme = serializers.ChoiceField(choices=UserPreferences.THEMES, required=False)
    primary_color = serializers.CharField(max_length=7, allow_blank=True, required=False)
    background_color = serializers.CharField(max_length=7, allow_blank=True, required=False)
    text_color = serializers.CharField(max_length=7, allow_blank=True, required=False)
    density = serializers.ChoiceField(choices=UserPreferences.DENSITIES, required=False)
    saved_filters = serializers.DictField(required=False)
    dashboard_layout_id = serializers.CharField(max_length=64, allow_blank=True, required=False)


class UserSerializer(serializers.Serializer):
    """A user as an administrator sees them (read only; see the input serializers below)."""

    id = serializers.UUIDField()
    username = serializers.CharField()
    email = serializers.CharField(allow_blank=True)
    display_name = serializers.CharField(allow_blank=True)
    is_active = serializers.BooleanField()
    is_super_admin = serializers.BooleanField()
    last_login_at = UTCDateTimeField(allow_null=True)
    designation = serializers.CharField()
    phone = serializers.CharField()
    photo_path = serializers.CharField()
    org_unit = serializers.UUIDField(allow_null=True)
    employee = serializers.UUIDField(
        allow_null=True, help_text="The user's employee record in the active organization."
    )


class UserCreateResultSerializer(UserSerializer):
    invite_sent = serializers.BooleanField(help_text="False: the account exists but the e-mail could not be sent.")


class UserCreateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=64)
    email = serializers.CharField(max_length=254)
    display_name = serializers.CharField(max_length=200)
    designation = serializers.CharField(max_length=150, allow_blank=True, required=False)
    phone = serializers.CharField(max_length=30, allow_blank=True, required=False)
    org_unit = serializers.UUIDField(allow_null=True, required=False)
    employee = serializers.UUIDField(allow_null=True, required=False)
    send_invite = serializers.BooleanField(default=True, help_text="E-mail a link to set the first password.")


class UserUpdateSerializer(serializers.Serializer):
    """`username` never changes (it is the sign-in name and the audit identity)."""

    email = serializers.CharField(max_length=254, required=False)
    display_name = serializers.CharField(max_length=200, required=False)
    designation = serializers.CharField(max_length=150, allow_blank=True, required=False)
    phone = serializers.CharField(max_length=30, allow_blank=True, required=False)
    org_unit = serializers.UUIDField(allow_null=True, required=False)
    employee = serializers.UUIDField(allow_null=True, required=False)


class EmployeeSerializer(serializers.ModelSerializer[Employee]):
    employee_no = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,29}$", max_length=30)
    org_unit = serializers.UUIDField(allow_null=True, required=False)
    user = serializers.UUIDField(allow_null=True, required=False)
    email = serializers.CharField(max_length=254, allow_blank=True, required=False)
    created_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = Employee
        validators: list[object] = []
        fields = [
            "id", "employee_no", "name_en", "name_bn", "designation", "org_unit", "phone", "email", "user",
            "is_active", "created_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_active"]

    def to_representation(self, instance: Employee) -> dict[str, object]:
        data = super().to_representation(instance)
        data["org_unit"] = str(instance.org_unit_id) if instance.org_unit_id else None
        data["user"] = str(instance.user_id) if instance.user_id else None
        return data


class EmployeeUpdateSerializer(EmployeeSerializer):
    employee_no = serializers.CharField(read_only=True)  # type: ignore[assignment]


class EffectiveAccessSerializer(serializers.Serializer):
    user = serializers.UUIDField()
    organization = serializers.UUIDField()
    is_super_admin = serializers.BooleanField()
    assignments = serializers.ListField(child=serializers.DictField())
    permissions = serializers.ListField(child=serializers.DictField())
