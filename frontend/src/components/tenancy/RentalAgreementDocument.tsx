import React from 'react'
import { formatDate, formatDateTime, formatINR } from '../../utils/application'
import type { AgreementSnapshot } from '../../types/leasing'

export interface RentalAgreementDocumentProps {
  snapshot?: AgreementSnapshot | null
  agreementHtml?: string | null
  acceptedAt?: string | null
  footer?: React.ReactNode
}

/**
 * RentalAgreementDocument
 * Clean, formal document presentation of a rental agreement used consistently
 * across Owner and Tenant portals. Expands naturally with page scroll.
 */
export const RentalAgreementDocument: React.FC<RentalAgreementDocumentProps> = ({
  snapshot,
  agreementHtml,
  acceptedAt,
  footer,
}) => {
  if (!snapshot) {
    if (!agreementHtml) return null
    return (
      <article className="w-full rounded-xl border border-[#E5E7EB] bg-white overflow-hidden">
        <div
          className="p-6 sm:p-8 text-sm text-[#1F2937] leading-relaxed space-y-3 [&_h1]:text-base [&_h1]:font-medium [&_h1]:text-[#111827] [&_h2]:text-sm [&_h2]:font-medium [&_h2]:text-[#111827] [&_h2]:mt-4 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5"
          dangerouslySetInnerHTML={{ __html: agreementHtml }}
        />
        {footer && (
          <div className="border-t border-[#E5E7EB] bg-[#F9FAFB]/60 px-6 sm:px-8 py-4">
            {footer}
          </div>
        )}
      </article>
    )
  }

  const { property, owner, tenant, terms, agreement_details: details } = snapshot

  const termConditions: Array<{ label: string; value: string }> = []
  if (details?.notice_period_days !== null && details?.notice_period_days !== undefined) {
    termConditions.push({
      label: 'Notice Period',
      value: `${details.notice_period_days} days`,
    })
  }
  if (details?.lock_in_months !== null && details?.lock_in_months !== undefined) {
    termConditions.push({
      label: 'Lock-in Period',
      value: `${details.lock_in_months} months`,
    })
  }
  if (details?.late_fee_terms) {
    termConditions.push({
      label: 'Late Payment Terms',
      value: details.late_fee_terms,
    })
  }
  if (details?.maintenance_terms) {
    termConditions.push({
      label: 'Maintenance Responsibilities',
      value: details.maintenance_terms,
    })
  }
  if (details?.utility_responsibility) {
    termConditions.push({
      label: 'Utilities Responsibility',
      value: details.utility_responsibility,
    })
  }
  if (terms.notes) {
    termConditions.push({
      label: 'Additional Notes',
      value: terms.notes,
    })
  }

  const clauses = details?.additional_clauses ?? []
  const hasTermsAndConditions = termConditions.length > 0
  const clausesSectionNumber = hasTermsAndConditions ? 5 : 4
  const acceptanceSectionNumber =
    clauses.length > 0 ? clausesSectionNumber + 1 : clausesSectionNumber

  return (
    <div className="space-y-2">
    <article
      className="w-full rounded-xl border border-[#E5E7EB] bg-white shadow-2xs text-[#1F2937] overflow-hidden"
    >
      <div className="p-6 sm:p-8">
      {/* Document Header */}
      <header className="border-b border-[#E5E7EB] pb-4 mb-6 text-center space-y-1">
        <h3 className="text-base sm:text-lg font-medium tracking-tight text-[#111827] uppercase">
          Rental Agreement
        </h3>
        {details?.jurisdiction && (
          <p className="text-xs text-[#6B7280]">{details.jurisdiction}</p>
        )}
      </header>

      <div className="space-y-6 text-xs sm:text-sm leading-relaxed">
        {/* 1. Parties to the Agreement */}
        <section className="space-y-3">
          <h4 className="text-sm font-medium text-[#111827] border-b border-[#F3F4F6] pb-1.5">
            1. Parties to the Agreement
          </h4>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1">
              <p className="text-xs font-medium text-[#6B7280]">Owner (Lessor)</p>
              <p className="font-medium text-[#111827]">{owner.full_name}</p>
              <p className="text-xs text-[#4B5563]">{owner.email}</p>
              {owner.phone_number && (
                <p className="text-xs text-[#4B5563]">{owner.phone_number}</p>
              )}
              {details?.owner_address && (
                <p className="text-xs text-[#4B5563] pt-0.5">{details.owner_address}</p>
              )}
            </div>
            <div className="space-y-1">
              <p className="text-xs font-medium text-[#6B7280]">Tenant (Lessee)</p>
              <p className="font-medium text-[#111827]">{tenant.full_name}</p>
              <p className="text-xs text-[#4B5563]">{tenant.email}</p>
              {tenant.phone_number && (
                <p className="text-xs text-[#4B5563]">{tenant.phone_number}</p>
              )}
              {details?.tenant_address && (
                <p className="text-xs text-[#4B5563] pt-0.5">{details.tenant_address}</p>
              )}
            </div>
          </div>
        </section>

        {/* 2. Property Details */}
        <section className="space-y-2">
          <h4 className="text-sm font-medium text-[#111827] border-b border-[#F3F4F6] pb-1.5">
            2. Property Details
          </h4>
          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-2 gap-x-4 text-xs sm:text-sm">
            <dt className="text-[#6B7280]">Property</dt>
            <dd className="font-medium text-[#111827]">
              {property.title} ({property.category} · {property.property_type})
            </dd>

            <dt className="text-[#6B7280]">Address</dt>
            <dd className="text-[#374151]">{property.full_address}</dd>

            {property.specs_summary && (
              <>
                <dt className="text-[#6B7280]">Specifications</dt>
                <dd className="text-[#374151]">{property.specs_summary}</dd>
              </>
            )}
          </dl>
        </section>

        {/* 3. Tenancy Terms */}
        <section className="space-y-2">
          <h4 className="text-sm font-medium text-[#111827] border-b border-[#F3F4F6] pb-1.5">
            3. Tenancy Terms
          </h4>
          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-2 gap-x-4 text-xs sm:text-sm">
            <dt className="text-[#6B7280]">Monthly Rent</dt>
            <dd className="font-medium text-[#111827] tabular-nums">
              {formatINR(terms.monthly_rent)} (due on day {terms.rent_due_day} of each month)
            </dd>

            <dt className="text-[#6B7280]">Security Deposit</dt>
            <dd className="font-medium text-[#111827] tabular-nums">
              {formatINR(terms.security_deposit)}
            </dd>

            <dt className="text-[#6B7280]">Lease Start Date</dt>
            <dd className="text-[#374151]">{formatDate(terms.start_date)}</dd>

            <dt className="text-[#6B7280]">Lease End Date</dt>
            <dd className="text-[#374151]">
              {terms.end_date ? formatDate(terms.end_date) : 'Open-ended (month-to-month)'}
            </dd>
          </dl>
        </section>

        {/* 4. Terms and Conditions (only when populated) */}
        {hasTermsAndConditions && (
          <section className="space-y-2">
            <h4 className="text-sm font-medium text-[#111827] border-b border-[#F3F4F6] pb-1.5">
              4. Terms and Conditions
            </h4>
            <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-2 gap-x-4 text-xs sm:text-sm">
              {termConditions.map((item) => (
                <React.Fragment key={item.label}>
                  <dt className="text-[#6B7280]">{item.label}</dt>
                  <dd className="text-[#374151] whitespace-pre-wrap">
                    {item.value}
                  </dd>
                </React.Fragment>
              ))}
            </dl>
          </section>
        )}

        {/* 5. Additional Agreed Clauses (only when present) */}
        {clauses.length > 0 && (
          <section className="space-y-2">
            <h4 className="text-sm font-medium text-[#111827] border-b border-[#F3F4F6] pb-1.5">
              {clausesSectionNumber}. Additional Agreed Clauses
            </h4>
            <ol className="list-decimal pl-5 space-y-2 text-xs sm:text-sm text-[#374151]">
              {clauses.map((clause, idx) => (
                <li key={`${clause.title}-${idx}`}>
                  <span className="font-medium text-[#111827]">{clause.title}: </span>
                  <span>{clause.body}</span>
                </li>
              ))}
            </ol>
          </section>
        )}

        {/* Acceptance */}
        <section className="space-y-2 pt-2 border-t border-[#E5E7EB]">
          <h4 className="text-sm font-medium text-[#111827]">
            {acceptanceSectionNumber}. Acceptance
          </h4>
          {acceptedAt ? (
            <p className="text-xs text-[#374151]">
              Accepted electronically by {tenant.full_name} on {formatDateTime(acceptedAt)}.
            </p>
          ) : (
            <p className="text-xs text-[#4B5563]">
              Pending tenant review and electronic acceptance.
            </p>
          )}
        </section>
      </div>
      </div>

      {footer && (
        <div className="border-t border-[#E5E7EB] bg-[#F9FAFB] px-6 sm:px-8 py-5">
          {footer}
        </div>
      )}
    </article>

    {snapshot.electronic_acceptance_notice && (
      <p className="px-1 text-left text-[11px] leading-relaxed text-[#6B7280]">
        <span className="font-medium text-[#4B5563]">Note:</span>{' '}
        {snapshot.electronic_acceptance_notice.replace(
          /^Electronic Confirmation Notice:\s*/i,
          ''
        )}
      </p>
    )}
    </div>
  )
}

export default RentalAgreementDocument

