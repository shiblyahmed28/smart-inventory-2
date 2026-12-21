"""Local user records linked to Keycloak identities. Keycloak owns passwords: there is no password field here."""

from django.db import models

from core.common.models import BaseModel, OrgOwnedModel, SoftDeleteModel


class User(BaseModel):
    """One row per Keycloak `sub`, created just-in-time on the first valid request (docs/modules/accounts.md).

    Not a Django auth user: `django.contrib.auth` is not installed (D-028). Authorization (roles, scope) lives in
    `core.rbac` (1.3), never in Keycloak. Profile, preferences and employee records hang off it (below).
    """

    keycloak_sub = models.CharField(max_length=64, unique=True)
    username = models.CharField(max_length=150, unique=True)
    email = models.EmailField(blank=True, default="")
    display_name = models.CharField(max_length=200, blank=True, default="")
    is_active = models.BooleanField(default=True)  # deactivated users are refused with 401; never deleted
    is_super_admin = models.BooleanField(
        default=False
    )  # bootstrapped by `create_super_admin` (1.2), never from a token
    last_login_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["username"]

    def __str__(self) -> str:
        return self.username

    # The attributes DRF and Django expect from a request user.
    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def is_anonymous(self) -> bool:
        return False


class UserProfile(BaseModel):
    """Who the user is at work. Created on first use (just-in-time users have none until then)."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    designation = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=30, blank=True, default="")
    # TBD: profile photo upload (TODO.md open gaps); not used yet.
    photo_path = models.CharField(max_length=300, blank=True, default="")
    # FUTURE(13.2): one global unit per person; a person in several organizations needs it on the membership (D-038).
    org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    def __str__(self) -> str:
        return f"profile of {self.user_id}"


class Employee(BaseModel, OrgOwnedModel, SoftDeleteModel):
    """A person who can receive stock, with or without a login. `user` links the ones who do have one."""

    employee_no = models.CharField(max_length=30)
    name_en = models.CharField(max_length=200)
    name_bn = models.CharField(max_length=200, blank=True, default="")
    designation = models.CharField(max_length=150, blank=True, default="")
    org_unit = models.ForeignKey(
        "organizations.OrgUnit", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    phone = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="employees")
    # FUTURE(13.2): external_ref for the HR sync.

    class Meta:
        ordering = ["employee_no"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "employee_no"], name="uniq_employee_no_per_org"),
            models.UniqueConstraint(
                fields=["organization", "user"],
                condition=models.Q(user__isnull=False),
                name="uniq_employee_user_per_org",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.employee_no} {self.name_en}"


class UserPreferences(BaseModel):
    """Per-user look and feel. Colours are optional overrides on top of the chosen theme."""

    LANGUAGES = (("en", "English"), ("bn", "বাংলা"))
    THEMES = (("classic", "Classic"), ("light", "Light"), ("dark", "Dark"), ("green", "Green"))
    DENSITIES = (("comfortable", "Comfortable"), ("compact", "Compact"))

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="preferences")
    language = models.CharField(max_length=2, choices=LANGUAGES, default="en")
    theme = models.CharField(max_length=10, choices=THEMES, default="classic")
    primary_color = models.CharField(max_length=7, blank=True, default="")
    background_color = models.CharField(max_length=7, blank=True, default="")
    text_color = models.CharField(max_length=7, blank=True, default="")
    density = models.CharField(max_length=12, choices=DENSITIES, default="comfortable")
    saved_filters = models.JSONField(default=dict, blank=True)
    dashboard_layout_id = models.CharField(max_length=64, blank=True, default="")

    def __str__(self) -> str:
        return f"preferences of {self.user_id}"
