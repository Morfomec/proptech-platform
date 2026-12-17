/**
 * Domain types for Leasing (Applications & Tenancies).
 * Strictly aligned with backend serializers in apps.leasing.
 */

export type ApplicationStatus =
  | 'submitted'
  | 'under_review'
  | 'approved'
  | 'rejected'
  | 'withdrawn'
  | 'tenancy_cancelled'

export interface ApplicationListItem {
  id: string
  listing: string
  listing_title: string
  property_id?: string
  property_title: string
  property_image_url?: string | null
  applicant: string
  applicant_name: string
  status: ApplicationStatus
  message: string | null
  tenancy_id?: string | null
  reviewed_at: string | null
  created_at: string
}

export interface ApplicationStatusHistoryItem {
  id: string
  previous_status: ApplicationStatus | string | null
  new_status: ApplicationStatus | string
  changed_by: string | null
  changed_by_name: string | null
  change_reason: string | null
  created_at: string
}

export interface ApplicationDetail extends ApplicationListItem {
  reviewed_by: string | null
  updated_at: string
  status_history: ApplicationStatusHistoryItem[]
}

export interface WithdrawApplicationPayload {
  change_reason?: string | null
}

export interface CreateApplicationPayload {
  listing_id: string
  message?: string | null
}

export type OwnerReviewApplicationStatus = 'under_review' | 'approved' | 'rejected'

export interface ReviewApplicationPayload {
  status: OwnerReviewApplicationStatus
  change_reason?: string | null
}

export type TenancyStatus =
  | 'pending'
  | 'confirmed'
  | 'active'
  | 'rejected'
  | 'ended'
  | 'cancelled'

export interface TenancyListItem {
  id: string
  property_id: string
  property_title?: string
  property_address?: string
  property_image_url?: string | null
  tenant_id: string
  tenant_name?: string
  application_id: string | null
  start_date: string | null
  end_date: string | null
  monthly_rent: string
  security_deposit: string
  status: TenancyStatus
  proposed_at?: string | null
  tenant_responded_at?: string | null
  rejection_reason?: string | null
  created_at: string
}

export type TermsProposalStatus = 'pending' | 'accepted' | 'rejected' | 'superseded'

export interface AgreementClause {
  title: string
  body: string
}

export interface AgreementDetailsPayload {
  owner_address?: string | null
  tenant_address?: string | null
  notice_period_days?: number | null
  lock_in_months?: number | null
  late_fee_terms?: string | null
  maintenance_terms?: string | null
  utility_responsibility?: string | null
  jurisdiction?: string | null
  additional_clauses?: AgreementClause[]
}

export interface AgreementSnapshot {
  version: number
  generated_at?: string
  property: {
    id: string
    title: string
    category: string
    property_type: string
    full_address: string
    specs_summary?: string
  }
  owner: {
    id: string
    full_name: string
    email: string
    phone_number?: string | null
  }
  tenant: {
    id: string
    full_name: string
    email: string
    phone_number?: string | null
  }
  terms: {
    start_date: string | null
    end_date: string | null
    monthly_rent: string
    security_deposit: string
    rent_due_day: number
    notes?: string | null
  }
  agreement_details: AgreementDetailsPayload
  missing_fields?: string[]
  electronic_acceptance_notice?: string
}

export interface AgreementPreviewPayload {
  property_id: string
  tenant_id: string
  tenancy_id?: string | null
  start_date: string
  end_date?: string | null
  monthly_rent: string | number
  security_deposit?: string | number
  rent_due_day?: number
  notes?: string | null
  agreement_details?: AgreementDetailsPayload
}

export interface AgreementPreviewData {
  version: number
  agreement_details: AgreementDetailsPayload
  agreement_snapshot: AgreementSnapshot
  agreement_html: string
  agreement_hash: string
  missing_fields: string[]
}

export interface TenancyTermsHistoryItem {
  id: string
  version: number
  status?: TermsProposalStatus
  responded_at?: string | null
  rejection_reason?: string | null
  proposed_by_id?: string | null
  monthly_rent: string
  security_deposit: string
  start_date: string
  end_date: string | null
  rent_due_day: number
  notes?: string | null
  agreement_details?: AgreementDetailsPayload
  agreement_snapshot?: AgreementSnapshot | null
  agreement_html?: string
  agreement_hash?: string
  agreement_document_id?: string | null
  accepted_by_id?: string | null
  accepted_ip?: string | null
  created_at: string
}

export interface TenancyDetail extends TenancyListItem {
  tenant_email?: string | null
  proposed_by_id?: string | null
  terms_history?: TenancyTermsHistoryItem[]
  rent_due_day: number | null
  actual_move_in_date: string | null
  actual_move_out_date: string | null
  notes: string | null
  updated_at: string
}

export interface CreateTenancyPayload {
  property_id: string
  tenant_id: string
  application_id?: string | null
  start_date: string
  end_date?: string | null
  monthly_rent: string | number
  security_deposit?: string | number
  rent_due_day?: number
  notes?: string | null
  agreement_details?: AgreementDetailsPayload
}

export interface RejectTenancyProposalPayload {
  reason?: string
}

export interface UpdateTenancyTermsPayload {
  start_date?: string
  end_date?: string | null
  monthly_rent?: string | number
  security_deposit?: string | number
  rent_due_day?: number
  notes?: string | null
  agreement_details?: AgreementDetailsPayload
}

export interface ActivateTenancyPayload {
  move_in_date?: string
}

export interface EndTenancyPayload {
  move_out_date?: string
  settle_deposit?: boolean
  deductions?: Array<{ reason: string; amount: string | number }>
  refund_amount?: string | number | null
  refund_reference?: string | null
}

export interface TenancySettlementPreview {
  tenancy_id: string
  agreed_deposit: string
  deposit_received: string
  prior_refunds: string
  deposit_held: string
  max_refundable_amount: string
  status: string
}


