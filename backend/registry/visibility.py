"""Who can see what across groups (spec §5.1, REQ-PRV-02, REQ-SEC-02).

Organizers see full details only for swimmers in their own groups. Swimmers in other
groups are visible only through the limited search summary (REQ-REG-11).
Super users see everything.
"""

from dataclasses import dataclass

from django.db.models import Q, QuerySet

from .models import GroupMembership, SwimGroup, Swimmer, Wristband

SEARCH_LIMIT = 50


def groups_for_user(user) -> QuerySet[SwimGroup]:
    """Groups whose data the user may see. Use this to scope every organizer query."""
    if not user.is_authenticated:
        return SwimGroup.objects.none()
    if user.is_superuser:
        return SwimGroup.objects.all()
    return SwimGroup.objects.filter(organizers=user)


def can_manage_group(user, group: SwimGroup) -> bool:
    """All organizers of a group have equal access to it (REQ-ROL-02)."""
    if not user.is_authenticated:
        return False
    return user.is_superuser or group.organizers.filter(pk=user.pk).exists()


def swimmers_for_user(user) -> QuerySet[Swimmer]:
    """Swimmers whose full record the user may see: members of their groups
    (REQ-PRV-02). Anyone else is only reachable through search (REQ-REG-11)."""
    if not user.is_authenticated:
        return Swimmer.objects.none()
    if user.is_superuser:
        return Swimmer.objects.all()
    return Swimmer.objects.filter(memberships__group__in=groups_for_user(user)).distinct()


def wristbands_for_user(user) -> QuerySet[Wristband]:
    """Bands the user's groups issued and manage (REQ-WRB-11). Other groups' bands
    worn by the user's swimmers are shown through visible_personal_bands."""
    return Wristband.objects.filter(issuing_group__in=groups_for_user(user))


def can_see_full_record(user, swimmer: Swimmer) -> bool:
    """Full details incl. emergency contact: super users, or organizers of the
    swimmer's groups (REQ-PRV-02)."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return swimmer.memberships.filter(group__organizers=user).exists()


# Editing shared details follows the same rule (REQ-REG-14).
can_edit_shared_details = can_see_full_record


@dataclass(frozen=True)
class SwimmerSummary:
    """What any organizer may see about any swimmer when searching (REQ-REG-11)."""

    swimmer_id: int
    name: str
    birth_month: int | None
    birth_year: int | None
    phone_last3: str
    in_my_groups: bool


def _findable(user, swimmers: QuerySet[Swimmer]) -> QuerySet[Swimmer]:
    """Drop swimmers who asked to be found only by their own groups (REQ-REG-17),
    unless they belong to one of the user's groups. Super users see everyone.
    Anonymised swimmers are never found (REQ-PRV-04)."""
    swimmers = swimmers.filter(anonymised_at__isnull=True)
    if user.is_superuser:
        return swimmers
    return swimmers.filter(
        Q(only_my_groups=False) | Q(memberships__group__in=groups_for_user(user))
    ).distinct()


def can_find(user, swimmer: Swimmer) -> bool:
    """Whether the swimmer could appear in this user's search or match check."""
    return _findable(user, Swimmer.objects.filter(pk=swimmer.pk)).exists()


def search_swimmers(user, query: str, limit: int = SEARCH_LIMIT) -> list[SwimmerSummary]:
    """Search all swimmers by name, across every group (REQ-REG-10).

    Every word in the query must match the start of the first or last name,
    case-insensitively. Results are limited summaries only.
    """
    if not user.is_authenticated:
        return []
    terms = query.split()
    if not terms:
        return []

    swimmers = _findable(user, Swimmer.objects.all())
    for term in terms:
        swimmers = swimmers.filter(Q(first_name__istartswith=term) | Q(last_name__istartswith=term))
    return _summaries(user, swimmers.order_by("last_name", "first_name", "id")[:limit])


def possible_matches(
    user, first_name: str, last_name: str, email: str, limit: int = SEARCH_LIMIT
) -> list[SwimmerSummary]:
    """Existing swimmers who may be the person about to be created (REQ-REG-13): the
    same full name, or the same email (case-insensitive). Results are limited
    summaries, so a match on email never reveals the stored address (REQ-REG-11)."""
    if not user.is_authenticated:
        return []
    same_name = Q(first_name__iexact=first_name.strip(), last_name__iexact=last_name.strip())
    condition = same_name
    if email.strip():
        condition |= Q(email__iexact=email.strip())
    swimmers = _findable(user, Swimmer.objects.filter(condition)).order_by(
        "last_name", "first_name", "id"
    )
    return _summaries(user, swimmers[:limit])


def _summaries(user, swimmers) -> list[SwimmerSummary]:
    swimmers = list(swimmers)
    my_group_ids = set(groups_for_user(user).values_list("id", flat=True))
    member_ids = set(
        GroupMembership.objects.filter(
            swimmer__in=[s.id for s in swimmers], group_id__in=my_group_ids
        ).values_list("swimmer_id", flat=True)
    )
    return [
        SwimmerSummary(
            swimmer_id=s.id,
            name=s.full_name,
            birth_month=s.birth_month,
            birth_year=s.birth_year,
            phone_last3=s.phone_last3,
            in_my_groups=user.is_superuser or s.id in member_ids,
        )
        for s in swimmers
    ]


def visible_memberships(user, swimmer: Swimmer) -> QuerySet[GroupMembership]:
    """Memberships (incl. group notes) the user may see: only their own groups'.
    Other groups the swimmer belongs to are not revealed (REQ-REG-11)."""
    return swimmer.memberships.filter(group__in=groups_for_user(user))


def visible_personal_bands(user, swimmer: Swimmer) -> QuerySet[Wristband]:
    """A swimmer's personal bands, with label and issuing group, for organizers who can
    see the swimmer (REQ-WRB-11)."""
    if not can_see_full_record(user, swimmer):
        return Wristband.objects.none()
    return swimmer.personal_bands.select_related("issuing_group")
