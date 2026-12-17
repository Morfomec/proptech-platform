from typing import Any, Dict, Optional

from django.apps import apps
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, QuerySet
from django.utils import timezone

from apps.core.permissions import _matches_user
from apps.listings.models import (
    Listing,
    ListingStatus,
    ReviewStatus,
    OPEN_LISTING_STATUSES,
)
from apps.listings.services.exceptions import (
    DuplicateOpenListingError,
    ListingNotFoundError,
    ListingOwnershipError,
    ListingStateError,
    PropertyImageRequiredError,
)
from apps.notifications.models import NotificationType, RelatedObjectType
from apps.notifications.services import create_notification
from apps.properties.models import Property, PropertyImage, PropertyStatus

EDITABLE_LISTING_FIELDS = {
    "title",
    "description",
    "monthly_rent",
    "security_deposit",
    "available_from",
}

FORBIDDEN_IMMUTABLE_FIELDS = {
    "property",
    "property_id",
    "owner",
    "owner_id",
    "status",
    "review_status",
    "reviewed_by",
    "reviewed_by_id",
    "reviewed_at",
    "rejection_reason",
    "published_at",
    "id",
    "created_at",
    "updated_at",
}


def _verify_owner_authentication(owner) -> None:
    """Verify that the supplied user is authenticated and not a platform administrator."""
    if not owner or not getattr(owner, "is_authenticated", False):
        raise ListingOwnershipError(
            {"owner": "An authenticated user is required for this operation."}
        )
    if getattr(owner, "is_platform_admin", False):
        raise ListingOwnershipError(
            {"owner": "Platform administrators have read-only oversight and cannot perform listing operations."}
        )


def _verify_listing_ownership(owner, listing_instance: Listing) -> None:
    """Verify that the listing's parent property belongs to the authenticated user."""
    _verify_owner_authentication(owner)
    if not _matches_user(listing_instance.owner, owner):
        raise ListingOwnershipError(
            {"listing": "You do not have permission to perform operations on this listing."}
        )


def _has_active_tenancy(property_id) -> bool:
    """Check via the authoritative Tenancy model whether the property has an active tenancy."""
    Tenancy = apps.get_model("leasing", "Tenancy")
    return Tenancy.objects.filter(property_id=property_id, status="active").exists()


def _prepare_property_for_publication(property_instance: Property) -> bool:
    """
    Ensure the associated property can back a published listing.

    - Properties in 'available' status remain available (returns False).
    - Properties in 'draft' status are eligible to transition to 'available' (returns True).
    - Properties in 'occupied', 'maintenance', or 'inactive' status are rejected.
    """
    if property_instance.status == PropertyStatus.AVAILABLE:
        return False

    if property_instance.status == PropertyStatus.DRAFT:
        return True

    raise ListingStateError(
        {
            "property": (
                f"Cannot publish listing while the property is in "
                f"'{property_instance.status}' status. The property must be available."
            )
        }
    )


def _promote_draft_property_to_available(property_instance: Property) -> None:
    """Transition a draft property to available within the active atomic transaction."""
    property_instance.status = PropertyStatus.AVAILABLE
    property_instance.full_clean()
    property_instance.save(update_fields=["status", "updated_at"])


@transaction.atomic
def create_listing(
    *,
    owner,
    property_instance: Property,
    validated_data: Dict[str, Any],
    publish: bool = False,
) -> Listing:
    """
    Create a new listing for a property owned by the authenticated user.

    - Verifies the property belongs to the owner.
    - Locks the property row to prevent concurrent open listing creation.
    - Enforces that no existing open listing (draft, published, paused) exists.
    - Newly created listings always start in draft status and draft review status.
    - Listings must be submitted for review and approved by an admin before publication.
    """
    _verify_owner_authentication(owner)

    if not _matches_user(property_instance.owner_id, owner):
        raise ListingOwnershipError(
            {"property": "You can only create listings for properties you own."}
        )

    # Acquire lock on the property to serialize concurrent listing creation
    locked_property = Property.objects.select_for_update().get(pk=property_instance.pk)

    # Check for existing open listing on this property
    has_open_listing = Listing.objects.filter(
        property=locked_property,
        status__in=OPEN_LISTING_STATUSES,
    ).exists()

    if has_open_listing:
        raise DuplicateOpenListingError(
            {
                "property": (
                    f"Property '{locked_property.title}' already has an active open listing. "
                    "Close the existing listing before creating a new one."
                )
            }
        )

    # Determine initial publication validation
    wants_publish = publish or validated_data.get("status") == ListingStatus.PUBLISHED

    if wants_publish:
        _prepare_property_for_publication(locked_property)
        if not locked_property.images.exists():
            raise PropertyImageRequiredError(
                {
                    "property": (
                        "A property must have at least one uploaded image before its listing can be published."
                    )
                }
            )

    # Sanitize payload: allow only editable content fields
    clean_data = {
        k: v for k, v in validated_data.items() if k in EDITABLE_LISTING_FIELDS
    }

    # All listings start as draft and review_status=draft
    listing = Listing(
        property=locked_property,
        status=ListingStatus.DRAFT,
        published_at=None,
        review_status=ReviewStatus.DRAFT,
        **clean_data,
    )

    listing.full_clean()
    listing.save()

    return listing


@transaction.atomic
def update_listing(
    *,
    owner,
    listing_instance: Listing,
    validated_data: Dict[str, Any],
) -> Listing:
    """
    Update editable details of an existing listing owned by the authenticated user.

    - Verifies ownership through the parent property.
    - Restricts modifications strictly to editable listing attributes:
      title, description, monthly_rent, security_deposit, available_from.
    - Rejects attempts to alter property association, ownership, review fields,
      status, or publication timestamps.
    - Editing an approved or published listing immediately invalidates approval:
      resets status=draft, review_status=draft, clears published_at, requiring re-review.
    """
    _verify_listing_ownership(owner, listing_instance)

    # Guard against attempts to mutate property or ownership
    if "property" in validated_data or "property_id" in validated_data:
        target_prop = validated_data.get("property") or validated_data.get("property_id")
        target_prop_pk = getattr(target_prop, "pk", target_prop)
        if str(target_prop_pk) != str(listing_instance.property_id):
            raise ListingOwnershipError(
                {"property": "The property association of a listing cannot be modified."}
            )

    if "owner" in validated_data or "owner_id" in validated_data:
        raise ListingOwnershipError(
            {"owner": "Listing ownership cannot be transferred or modified."}
        )

    # Lock row to avoid concurrent overwrite
    listing = Listing.objects.select_for_update().get(pk=listing_instance.pk)

    # Apply only permitted editable attributes
    for field_name in EDITABLE_LISTING_FIELDS:
        if field_name in validated_data:
            setattr(listing, field_name, validated_data[field_name])

    # If the listing was previously approved or published, editing it immediately invalidates approval
    if listing.review_status == ReviewStatus.APPROVED or listing.status == ListingStatus.PUBLISHED:
        listing.status = ListingStatus.DRAFT
        listing.review_status = ReviewStatus.DRAFT
        listing.published_at = None

    listing.full_clean()
    listing.save()
    return listing


@transaction.atomic
def publish_listing(
    *,
    owner,
    listing_instance: Listing,
) -> Listing:
    """
    Publish or unpause an already approved listing by the owner.

    - Verifies ownership.
    - Requires review_status == ReviewStatus.APPROVED.
    - Idempotent if already published.
    - Prohibits publishing closed listings directly.
    - Sets published_at on initial publication and preserves it when republishing paused listings.
    """
    _verify_listing_ownership(owner, listing_instance)

    locked_property = Property.objects.select_for_update().get(pk=listing_instance.property_id)
    listing = Listing.objects.select_for_update().get(pk=listing_instance.pk)

    # Reopening closed listings directly is prohibited
    if listing.status == ListingStatus.CLOSED:
        raise ListingStateError(
            {
                "status": (
                    "Closed listings cannot be published directly. "
                    "Please create a new listing for the property."
                )
            }
        )

    # Reject publication if an active tenancy exists, even if property.status is out of sync
    if _has_active_tenancy(locked_property.pk):
        raise ListingStateError(
            {
                "property": (
                    "Cannot publish listing while the property has an active tenancy."
                )
            }
        )

    # Idempotent if already published
    if listing.status == ListingStatus.PUBLISHED:
        return listing

    # Verify that the associated property has at least one uploaded image before publishing
    if not locked_property.images.exists():
        raise PropertyImageRequiredError(
            {
                "property": (
                    "A property must have at least one uploaded image before its listing can be published."
                )
            }
        )

    # Validate physical property status
    should_promote_property = _prepare_property_for_publication(locked_property)

    # Direct publication without admin approval is prohibited
    if listing.review_status != ReviewStatus.APPROVED:
        raise ListingStateError(
            {
                "status": (
                    "Listings cannot be published without administrator approval. "
                    "Please submit the listing for approval first."
                )
            }
        )

    # Verify no other open listing exists on the property
    has_conflicting_open = (
        Listing.objects.filter(
            property_id=listing.property_id,
            status__in=OPEN_LISTING_STATUSES,
        )
        .exclude(pk=listing.pk)
        .exists()
    )

    if has_conflicting_open:
        raise DuplicateOpenListingError(
            {"property": "Another active listing is already open for this property."}
        )

    listing.status = ListingStatus.PUBLISHED

    # Set published_at only on first publication; preserve historical timestamp on republish
    if listing.published_at is None:
        listing.published_at = timezone.now()

    listing.full_clean()
    listing.save()

    if should_promote_property:
        _promote_draft_property_to_available(locked_property)

    return listing


@transaction.atomic
def pause_listing(
    *,
    owner,
    listing_instance: Listing,
) -> Listing:
    """
    Pause a published listing, temporarily withholding it from active display.

    - Verifies ownership.
    - Only published listings may be paused.
    - Idempotent if already paused.
    - Preserves historical published_at timestamp.
    """
    _verify_listing_ownership(owner, listing_instance)

    listing = Listing.objects.select_for_update().get(pk=listing_instance.pk)

    # Idempotent if already paused
    if listing.status == ListingStatus.PAUSED:
        return listing

    if listing.status != ListingStatus.PUBLISHED:
        raise ListingStateError(
            {
                "status": (
                    f"Cannot pause a listing in '{listing.status}' status. "
                    "Only published listings can be paused."
                )
            }
        )

    listing.status = ListingStatus.PAUSED
    listing.full_clean()
    listing.save()
    return listing


@transaction.atomic
def close_listing(
    *,
    owner,
    listing_instance: Listing,
) -> Listing:
    """
    Close an open listing (draft, published, or paused).

    - Verifies ownership.
    - Idempotent if already closed.
    - Releases the property's partial unique constraint so that new listings can be opened.
    """
    _verify_listing_ownership(owner, listing_instance)

    listing = Listing.objects.select_for_update().get(pk=listing_instance.pk)

    # Idempotent if already closed
    if listing.status == ListingStatus.CLOSED:
        return listing

    listing.status = ListingStatus.CLOSED
    listing.full_clean()
    listing.save()
    return listing


def get_listing_by_id(*, listing_id) -> Listing:
    """
    Retrieve a listing by primary key, or raise ListingNotFoundError.
    """
    try:
        return Listing.objects.select_related("property", "property__owner").get(pk=listing_id)
    except Listing.DoesNotExist:
        raise ListingNotFoundError(f"Listing with id '{listing_id}' does not exist.")


@transaction.atomic
def submit_listing_for_approval(
    *,
    owner,
    listing_instance: Listing,
) -> Listing:
    """
    Submit a draft or rejected listing for platform administrator approval.

    - Verifies ownership through the parent property.
    - Listing must be in 'draft' status.
    - Parent property must be in 'draft' or 'available' status.
    - Requires non-empty title and valid non-negative monthly_rent.
    - Requires at least one property image.
    - Clears previous rejection_reason.
    - Sets review_status='pending' and keeps status='draft'.
    """
    _verify_listing_ownership(owner, listing_instance)

    locked_property = Property.objects.select_for_update().get(pk=listing_instance.property_id)
    listing = Listing.objects.select_for_update().get(pk=listing_instance.pk)

    if listing.status != ListingStatus.DRAFT:
        raise ListingStateError(
            {
                "status": (
                    f"Cannot submit a listing in '{listing.status}' status for review. "
                    "Only draft listings can be submitted."
                )
            }
        )

    is_previously_approved_edit = (
        listing.reviewed_at is not None or listing.published_at is not None
    )
    allowed_property_statuses = [PropertyStatus.DRAFT, PropertyStatus.AVAILABLE]
    if is_previously_approved_edit:
        allowed_property_statuses.append(PropertyStatus.OCCUPIED)

    if locked_property.status not in allowed_property_statuses:
        raise ListingStateError(
            {
                "property": (
                    f"Cannot submit listing while property is in '{locked_property.status}' status. "
                    "The property must be available or draft."
                )
            }
        )

    if not listing.title or not str(listing.title).strip():
        raise ListingStateError(
            {"title": "A title is required before submitting for approval."}
        )

    if listing.monthly_rent is None or listing.monthly_rent < 0:
        raise ListingStateError(
            {"monthly_rent": "Monthly rent must be greater than or equal to zero."}
        )

    if not locked_property.images.exists():
        raise PropertyImageRequiredError(
            {
                "property": (
                    "A property must have at least one uploaded image before its listing can be submitted for approval."
                )
            }
        )

    listing.review_status = ReviewStatus.PENDING
    listing.status = ListingStatus.DRAFT
    listing.rejection_reason = None
    listing.full_clean()
    listing.save(update_fields=["review_status", "status", "rejection_reason", "updated_at"])
    return listing


@transaction.atomic
def approve_listing(
    *,
    admin_user,
    listing_instance: Listing,
) -> Listing:
    """
    Approve a pending listing and publish it to the marketplace.

    - Enforces admin authorization.
    - Promotes draft parent property to 'available'.
    - Validates at least one image exists.
    - Sets review_status='approved', status='published'.
    - Sets reviewed_by, reviewed_at, and clears rejection_reason.
    - Dispatches notification to owner.
    """
    if not admin_user or not getattr(admin_user, "is_authenticated", False) or not (
        getattr(admin_user, "is_platform_admin", False)
        or getattr(admin_user, "is_staff", False)
        or getattr(admin_user, "is_superuser", False)
    ):
        raise ListingOwnershipError(
            {"admin": "Only platform administrators can approve listings."}
        )

    locked_property = Property.objects.select_for_update().get(pk=listing_instance.property_id)
    listing = Listing.objects.select_for_update().get(pk=listing_instance.pk)

    if listing.status == ListingStatus.CLOSED:
        raise ListingStateError({"status": "Closed listings cannot be approved or published."})

    has_conflicting = (
        Listing.objects.filter(
            property_id=listing.property_id,
            status=ListingStatus.PUBLISHED,
        )
        .exclude(pk=listing.pk)
        .exists()
    )
    if has_conflicting:
        raise DuplicateOpenListingError(
            {"property": "Another active listing is already published for this property."}
        )

    if not locked_property.images.exists():
        raise PropertyImageRequiredError(
            {
                "property": (
                    "A property must have at least one uploaded image before its listing can be approved."
                )
            }
        )

    is_occupied = _has_active_tenancy(locked_property.pk) or locked_property.status == PropertyStatus.OCCUPIED

    if is_occupied:
        # Approve the listing edits without publishing or altering occupied property availability
        listing.review_status = ReviewStatus.APPROVED
        listing.status = ListingStatus.PAUSED
        listing.reviewed_by = admin_user
        listing.reviewed_at = timezone.now()
        listing.rejection_reason = None

        listing.full_clean()
        listing.save()

        owner = listing.owner
        if owner:
            create_notification(
                user=owner,
                notification_type=NotificationType.LISTING_APPROVED,
                title=f"Listing Approved: {listing.title}",
                message=(
                    f"Your listing for '{locked_property.title}' has been approved by the platform "
                    "administration and remains paused while the property has an active tenancy."
                ),
                related_object_type=RelatedObjectType.LISTING,
                related_object_id=listing.id,
            )
        return listing

    should_promote_property = _prepare_property_for_publication(locked_property)

    listing.review_status = ReviewStatus.APPROVED
    listing.status = ListingStatus.PUBLISHED
    listing.reviewed_by = admin_user
    listing.reviewed_at = timezone.now()
    listing.rejection_reason = None
    if listing.published_at is None:
        listing.published_at = timezone.now()

    listing.full_clean()
    listing.save()

    if should_promote_property:
        _promote_draft_property_to_available(locked_property)

    owner = listing.owner
    if owner:
        create_notification(
            user=owner,
            notification_type=NotificationType.LISTING_APPROVED,
            title=f"Listing Approved: {listing.title}",
            message=f"Your listing for '{locked_property.title}' has been approved by the platform administration and is now published.",
            related_object_type=RelatedObjectType.LISTING,
            related_object_id=listing.id,
        )

    return listing


@transaction.atomic
def reject_listing(
    *,
    admin_user,
    listing_instance: Listing,
    rejection_reason: str,
) -> Listing:
    """
    Reject a listing with a mandatory reason.

    - Enforces admin authorization.
    - Requires non-empty rejection_reason.
    - Sets review_status='rejected', status='draft'.
    - Sets reviewed_by, reviewed_at, and rejection_reason.
    - Dispatches notification to owner with reason.
    """
    if not admin_user or not getattr(admin_user, "is_authenticated", False) or not (
        getattr(admin_user, "is_platform_admin", False)
        or getattr(admin_user, "is_staff", False)
        or getattr(admin_user, "is_superuser", False)
    ):
        raise ListingOwnershipError(
            {"admin": "Only platform administrators can reject listings."}
        )

    if not rejection_reason or not str(rejection_reason).strip():
        raise DjangoValidationError({"rejection_reason": "A non-empty rejection reason is required."})

    listing = Listing.objects.select_for_update().get(pk=listing_instance.pk)

    listing.review_status = ReviewStatus.REJECTED
    listing.status = ListingStatus.DRAFT
    listing.reviewed_by = admin_user
    listing.reviewed_at = timezone.now()
    listing.rejection_reason = str(rejection_reason).strip()

    listing.full_clean()
    listing.save(update_fields=["review_status", "status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])

    owner = listing.owner
    if owner:
        create_notification(
            user=owner,
            notification_type=NotificationType.LISTING_REJECTED,
            title=f"Listing Rejected: {listing.title}",
            message=f"Your listing for '{listing.property.title}' was rejected by the platform administration. Reason: {listing.rejection_reason}",
            related_object_type=RelatedObjectType.LISTING,
            related_object_id=listing.id,
        )

    return listing


def get_public_listings_queryset(queryset: Optional[QuerySet] = None) -> QuerySet:
    """
    Filter a Listing queryset to records eligible for public rental discovery:
    - Listing status is 'published' (excludes draft, paused, closed)
    - Review status is 'approved' (excludes draft, pending, rejected)
    - Parent Property status is 'available' (excludes draft, maintenance, inactive, occupied)
    - Parent Property has no active tenancy
    - Parent Property has at least one uploaded image (publication eligibility)
    """
    Tenancy = apps.get_model("leasing", "Tenancy")
    base_qs = queryset if queryset is not None else Listing.objects.all()
    has_image_subquery = Exists(
        PropertyImage.objects.filter(property_id=OuterRef("property_id"))
    )
    active_tenancy_subquery = Exists(
        Tenancy.objects.filter(property_id=OuterRef("property_id"), status="active")
    )
    return base_qs.filter(
        has_image_subquery,
        ~active_tenancy_subquery,
        status=ListingStatus.PUBLISHED,
        review_status=ReviewStatus.APPROVED,
        property__status=PropertyStatus.AVAILABLE,
    )


def get_visible_listings_for_user(
    *,
    user,
    queryset: Optional[QuerySet] = None,
) -> QuerySet:
    """
    Resolve listing visibility for detail endpoints:
    - Anonymous users and non-owners see only publicly discoverable listings (published + approved).
    - Platform admins see all listings for read-only oversight.
    - Authenticated owners see publicly discoverable listings plus all listings
      belonging to their own properties (regardless of draft/pending/rejected/paused/closed state).
    """
    base_qs = queryset if queryset is not None else Listing.objects.all()
    if not user or not getattr(user, "is_authenticated", False):
        return get_public_listings_queryset(base_qs)
    if getattr(user, "is_platform_admin", False):
        return base_qs

    Tenancy = apps.get_model("leasing", "Tenancy")
    has_image_subquery = Exists(
        PropertyImage.objects.filter(property_id=OuterRef("property_id"))
    )
    active_tenancy_subquery = Exists(
        Tenancy.objects.filter(property_id=OuterRef("property_id"), status="active")
    )
    return base_qs.annotate(
        _has_property_image=has_image_subquery,
        _has_active_tenancy=active_tenancy_subquery,
    ).filter(
        Q(
            status=ListingStatus.PUBLISHED,
            review_status=ReviewStatus.APPROVED,
            property__status=PropertyStatus.AVAILABLE,
            _has_property_image=True,
            _has_active_tenancy=False,
        )
        | Q(property__owner=user)
    )


def get_listing_for_owner(*, owner, listing_id) -> Listing:
    """
    Retrieve a listing by primary key and verify that it belongs to the authenticated owner.
    """
    listing = get_listing_by_id(listing_id=listing_id)
    _verify_listing_ownership(owner, listing)
    return listing

