import hashlib
import io
import json
import logging
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.documents.models import Document, DocumentType
from apps.documents.storage import private_document_storage

logger = logging.getLogger(__name__)

ELECTRONIC_ACCEPTANCE_NOTICE = (
    "Electronic Confirmation Notice: Acceptance of this proposal records an electronic "
    "confirmation of the agreed rental terms between the owner and tenant. It does not "
    "constitute a legally binding digital signature or statutory lease registration under "
    "applicable local law."
)


def _stringify_date(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, (date, datetime)):
        return val.isoformat()
    return str(val)


def _stringify_decimal(val: Any) -> str:
    if val is None:
        return "0.00"
    if isinstance(val, Decimal):
        return f"{val:.2f}"
    return f"{Decimal(str(val)):.2f}"


def _get_user_phone(user) -> Optional[str]:
    try:
        profile = user.profile
        return profile.phone_number or None
    except Exception:
        return None


def _get_user_full_name(user) -> str:
    full_name = f"{user.first_name} {user.last_name}".strip()
    return full_name or user.email


def _normalize_agreement_details(raw_details: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    details = raw_details or {}
    clauses: List[Dict[str, str]] = []
    for item in details.get("additional_clauses") or []:
        if isinstance(item, dict):
            title = str(item.get("title") or "").strip()
            body = str(item.get("body") or "").strip()
            if title or body:
                clauses.append({"title": title or "Clause", "body": body})

    def _clean_str(key: str) -> Optional[str]:
        val = details.get(key)
        if val is None:
            return None
        cleaned = str(val).strip()
        return cleaned or None

    return {
        "owner_address": _clean_str("owner_address"),
        "tenant_address": _clean_str("tenant_address"),
        "notice_period_days": details.get("notice_period_days"),
        "lock_in_months": details.get("lock_in_months"),
        "late_fee_terms": _clean_str("late_fee_terms"),
        "maintenance_terms": _clean_str("maintenance_terms"),
        "utility_responsibility": _clean_str("utility_responsibility"),
        "jurisdiction": _clean_str("jurisdiction"),
        "additional_clauses": clauses,
    }


def build_agreement_snapshot(
    *,
    property_instance,
    owner,
    tenant,
    start_date,
    end_date,
    monthly_rent,
    security_deposit,
    rent_due_day: int,
    notes: Optional[str] = None,
    agreement_details: Optional[Dict[str, Any]] = None,
    version: int = 1,
) -> Dict[str, Any]:
    """
    Build a deterministic, immutable JSON snapshot of the rental agreement
    strictly from trusted server-side models and validated inputs.
    Does not invent missing addresses, jurisdiction, or legal clauses.
    """
    normalized_details = _normalize_agreement_details(agreement_details)

    address_parts = [
        property_instance.address_line_1,
        property_instance.address_line_2,
        property_instance.locality,
        property_instance.city,
        property_instance.district,
        property_instance.state,
        property_instance.pin_code,
    ]
    full_address = ", ".join(str(p).strip() for p in address_parts if p and str(p).strip())

    specs = []
    if property_instance.built_up_area is not None:
        specs.append(f"{property_instance.built_up_area} sq.ft")
    if property_instance.bedrooms is not None:
        specs.append(f"{property_instance.bedrooms} Bedroom(s)")
    if property_instance.bathrooms is not None:
        specs.append(f"{property_instance.bathrooms} Bathroom(s)")
    if property_instance.furnishing_status:
        specs.append(str(property_instance.get_furnishing_status_display()))

    missing_fields: List[str] = []
    for field_key in ("owner_address", "tenant_address", "jurisdiction", "notice_period_days"):
        if normalized_details.get(field_key) is None:
            missing_fields.append(field_key)

    return {
        "version": version,
        "generated_at": timezone.now().isoformat(),
        "property": {
            "id": str(property_instance.id),
            "title": property_instance.title,
            "category": property_instance.get_category_display(),
            "property_type": property_instance.get_property_type_display(),
            "full_address": full_address,
            "specs_summary": " · ".join(specs),
        },
        "owner": {
            "id": str(owner.id),
            "full_name": _get_user_full_name(owner),
            "email": owner.email,
            "phone_number": _get_user_phone(owner),
        },
        "tenant": {
            "id": str(tenant.id),
            "full_name": _get_user_full_name(tenant),
            "email": tenant.email,
            "phone_number": _get_user_phone(tenant),
        },
        "terms": {
            "start_date": _stringify_date(start_date),
            "end_date": _stringify_date(end_date),
            "monthly_rent": _stringify_decimal(monthly_rent),
            "security_deposit": _stringify_decimal(security_deposit),
            "rent_due_day": int(rent_due_day),
            "notes": str(notes).strip() if notes and str(notes).strip() else None,
        },
        "agreement_details": normalized_details,
        "missing_fields": missing_fields,
        "electronic_acceptance_notice": ELECTRONIC_ACCEPTANCE_NOTICE,
    }


def render_agreement_html(snapshot: Dict[str, Any]) -> str:
    """Render the server-side HTML agreement preview from the trusted snapshot."""
    return render_to_string("leasing/rental_agreement.html", {"snapshot": snapshot}).strip()


def compute_agreement_hash(snapshot: Dict[str, Any], rendered_html: str) -> str:
    """
    Compute a deterministic SHA-256 digest of the canonical snapshot and rendered HTML,
    excluding volatile generation timestamps so preview and proposal creation match.
    """
    deterministic_snapshot = {
        k: v for k, v in snapshot.items() if k != "generated_at"
    }
    canonical_payload = json.dumps(
        {"snapshot": deterministic_snapshot, "html": rendered_html},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()


def build_agreement_artifacts(
    *,
    property_instance,
    owner,
    tenant,
    start_date,
    end_date,
    monthly_rent,
    security_deposit,
    rent_due_day: int,
    notes: Optional[str] = None,
    agreement_details: Optional[Dict[str, Any]] = None,
    version: int = 1,
) -> tuple[Dict[str, Any], Dict[str, Any], str, str]:
    """
    Build normalized details, immutable snapshot, rendered HTML, and SHA-256 hash.
    """
    normalized_details = _normalize_agreement_details(agreement_details)
    snapshot = build_agreement_snapshot(
        property_instance=property_instance,
        owner=owner,
        tenant=tenant,
        start_date=start_date,
        end_date=end_date,
        monthly_rent=monthly_rent,
        security_deposit=security_deposit,
        rent_due_day=rent_due_day,
        notes=notes,
        agreement_details=normalized_details,
        version=version,
    )
    html = render_agreement_html(snapshot)
    agreement_hash = compute_agreement_hash(snapshot, html)
    return normalized_details, snapshot, html, agreement_hash


def generate_agreement_pdf_bytes(
    *,
    snapshot: Dict[str, Any],
    version: int,
    agreement_hash: str,
    accepted_at: Optional[datetime] = None,
    accepted_by=None,
) -> bytes:
    """
    Generate a clean A4 PDF directly from the accepted server-side snapshot using ReportLab.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"Rental Agreement v{version}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AgreementTitle",
        parent=styles["Heading1"],
        fontSize=15,
        leading=19,
        textColor=colors.HexColor("#111827"),
        spaceAfter=4,
    )
    heading_style = ParagraphStyle(
        "AgreementSectionHeading",
        parent=styles["Heading2"],
        fontSize=11,
        leading=14,
        textColor=colors.HexColor("#1F2937"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "AgreementBody",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#374151"),
    )
    muted_style = ParagraphStyle(
        "AgreementMuted",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#6B7280"),
    )

    details = snapshot.get("agreement_details") or {}
    prop = snapshot.get("property") or {}
    owner_info = snapshot.get("owner") or {}
    tenant_info = snapshot.get("tenant") or {}
    terms = snapshot.get("terms") or {}

    story = [
        Paragraph(f"RENTAL AGREEMENT (Version {version})", title_style),
        Paragraph(
            f"Jurisdiction: {details.get('jurisdiction') or 'Not specified'}",
            muted_style,
        ),
        Spacer(1, 8),
        Paragraph("1. Parties", heading_style),
        Paragraph(
            f"<b>Owner (Lessor):</b> {owner_info.get('full_name')} "
            f"({owner_info.get('email')})"
            + (f", {owner_info.get('phone_number')}" if owner_info.get("phone_number") else ""),
            body_style,
        ),
        Paragraph(
            f"<b>Owner Address:</b> {details.get('owner_address') or 'Not provided'}",
            body_style,
        ),
        Spacer(1, 4),
        Paragraph(
            f"<b>Tenant (Lessee):</b> {tenant_info.get('full_name')} "
            f"({tenant_info.get('email')})"
            + (f", {tenant_info.get('phone_number')}" if tenant_info.get("phone_number") else ""),
            body_style,
        ),
        Paragraph(
            f"<b>Tenant Address:</b> {details.get('tenant_address') or 'Not provided'}",
            body_style,
        ),
        Paragraph("2. Property Details", heading_style),
        Paragraph(
            f"<b>Property:</b> {prop.get('title')} ({prop.get('category')} / {prop.get('property_type')})",
            body_style,
        ),
        Paragraph(f"<b>Address:</b> {prop.get('full_address')}", body_style),
    ]

    if prop.get("specs_summary"):
        story.append(Paragraph(f"<b>Specifications:</b> {prop['specs_summary']}", body_style))

    story.append(Paragraph("3. Financial &amp; Lease Terms", heading_style))
    terms_rows = [
        ["Monthly Rent", f"INR {terms.get('monthly_rent')} (due day {terms.get('rent_due_day')})"],
        ["Security Deposit", f"INR {terms.get('security_deposit')}"],
        ["Lease Start Date", str(terms.get("start_date") or "")],
        ["Lease End Date", str(terms.get("end_date") or "Open-ended (month-to-month)")],
        [
            "Notice Period",
            f"{details['notice_period_days']} days"
            if details.get("notice_period_days") is not None
            else "Not specified",
        ],
    ]
    if details.get("lock_in_months") is not None:
        terms_rows.append(["Lock-in Period", f"{details['lock_in_months']} months"])
    if details.get("late_fee_terms"):
        terms_rows.append(["Late Payment Terms", details["late_fee_terms"]])
    if details.get("maintenance_terms"):
        terms_rows.append(["Maintenance", details["maintenance_terms"]])
    if details.get("utility_responsibility"):
        terms_rows.append(["Utilities", details["utility_responsibility"]])

    table = Table(terms_rows, colWidths=[48 * mm, 124 * mm])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#1F2937")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E5E7EB")),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F9FAFB")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(table)

    if terms.get("notes"):
        story.append(Spacer(1, 5))
        story.append(Paragraph(f"<b>Proposal Notes:</b> {terms['notes']}", body_style))

    clauses = details.get("additional_clauses") or []
    if clauses:
        story.append(Paragraph("4. Additional Clauses", heading_style))
        for idx, clause in enumerate(clauses, start=1):
            story.append(
                Paragraph(
                    f"<b>{idx}. {clause.get('title', 'Clause')}:</b> {clause.get('body', '')}",
                    body_style,
                )
            )

    story.append(Spacer(1, 10))
    story.append(Paragraph("5. Electronic Acceptance Record", heading_style))
    accepted_name = _get_user_full_name(accepted_by) if accepted_by else tenant_info.get("full_name")
    accepted_ts = accepted_at.isoformat() if accepted_at else "Pending"
    story.append(
        Paragraph(
            f"<b>Accepted By:</b> {accepted_name}<br/>"
            f"<b>Accepted At:</b> {accepted_ts}<br/>"
            f"<b>Agreement Version:</b> v{version}<br/>"
            f"<b>Content SHA-256:</b> {agreement_hash}",
            muted_style,
        )
    )
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            snapshot.get("electronic_acceptance_notice") or ELECTRONIC_ACCEPTANCE_NOTICE,
            muted_style,
        )
    )

    doc.build(story)
    return buffer.getvalue()


@transaction.atomic
def create_and_attach_agreement_pdf(
    *,
    tenancy,
    terms_history,
    accepted_by,
    accepted_at: datetime,
) -> Document:
    """
    Generate the final PDF from the accepted snapshot and store it privately
    in `private_document_storage` as a `Document(document_type='rental_agreement')`.
    Cleans up the stored file if DB persistence fails.
    """
    pdf_bytes = generate_agreement_pdf_bytes(
        snapshot=terms_history.agreement_snapshot,
        version=terms_history.version,
        agreement_hash=terms_history.agreement_hash,
        accepted_at=accepted_at,
        accepted_by=accepted_by,
    )

    storage_path = f"documents/{uuid.uuid4().hex}.pdf"
    stored_key = private_document_storage.save(storage_path, io.BytesIO(pdf_bytes))

    try:
        title = f"Rental Agreement v{terms_history.version} - {tenancy.property.title}"[:255]
        filename = f"rental_agreement_v{terms_history.version}.pdf"
        document = Document(
            uploaded_by=accepted_by,
            tenancy=tenancy,
            document_type=DocumentType.RENTAL_AGREEMENT,
            title=title,
            file_url=stored_key,
            original_filename=filename,
            mime_type="application/pdf",
            file_size_bytes=len(pdf_bytes),
        )
        document.full_clean()
        document.save()
        return document
    except Exception:
        try:
            private_document_storage.delete(stored_key)
        except Exception:
            logger.exception("Failed to clean up generated agreement PDF: %s", stored_key)
        raise

