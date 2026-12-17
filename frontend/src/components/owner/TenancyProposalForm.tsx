import React, { useState } from 'react'
import { Alert, Button, Input, Textarea } from '../ui'
import { usePreviewTenancyAgreement } from '../../hooks/useOwnerTenancies'
import { extractApiErrorMessage } from '../../utils/application'
import { AgreementDetailsFields } from './AgreementDetailsFields'
import { RentalAgreementDocument } from '../tenancy/RentalAgreementDocument'
import {
  toAgreementDetailsPayload,
  validateAgreementDetailsForm,
  type AgreementDetailsFormState,
} from '../../utils/tenancy'
import type { AgreementDetailsPayload, AgreementPreviewData } from '../../types/leasing'

export interface TenancyProposalFormInitialValues {
  startDate: string
  endDate: string
  monthlyRent: string
  securityDeposit: string
  rentDueDay: string
  notes: string
  agreementDetails: AgreementDetailsFormState
}

export interface TenancyProposalSubmitPayload {
  start_date: string
  end_date: string | null
  monthly_rent: string
  security_deposit: string
  rent_due_day: number
  notes: string | null
  agreement_details?: AgreementDetailsPayload
}

export interface TenancyProposalFormProps {
  initialValues: TenancyProposalFormInitialValues
  propertyId: string
  tenantId: string
  tenancyId?: string
  submitLabel: string
  loadingText: string
  isSubmitting: boolean
  submitError: string | null
  onSubmit: (payload: TenancyProposalSubmitPayload) => Promise<void> | void
  onCancel: () => void
}

export const TenancyProposalForm: React.FC<TenancyProposalFormProps> = ({
  initialValues,
  propertyId,
  tenantId,
  tenancyId,
  submitLabel,
  loadingText,
  isSubmitting,
  submitError,
  onSubmit,
  onCancel,
}) => {
  const previewMutation = usePreviewTenancyAgreement()

  const [startDate, setStartDate] = useState(initialValues.startDate)
  const [endDate, setEndDate] = useState(initialValues.endDate)
  const [monthlyRent, setMonthlyRent] = useState(initialValues.monthlyRent)
  const [securityDeposit, setSecurityDeposit] = useState(initialValues.securityDeposit)
  const [rentDueDay, setRentDueDay] = useState(initialValues.rentDueDay)
  const [notes, setNotes] = useState(initialValues.notes)
  const [agreementDetails, setAgreementDetails] = useState<AgreementDetailsFormState>(
    initialValues.agreementDetails
  )

  const [previewData, setPreviewData] = useState<AgreementPreviewData | null>(null)
  const [hasPreviewedOnce, setHasPreviewedOnce] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [validationError, setValidationError] = useState<string | null>(null)

  const invalidatePreview = () => {
    if (previewData) setPreviewData(null)
    if (previewError) setPreviewError(null)
  }

  const validateFields = (): { parsedDueDay: number } | null => {
    if (!propertyId) {
      setValidationError('Property identifier could not be resolved for this application.')
      return null
    }
    if (!startDate) {
      setValidationError('Please select a tenancy start date.')
      return null
    }
    if (endDate && endDate < startDate) {
      setValidationError('End date cannot be earlier than the start date.')
      return null
    }

    const parsedRent = Number(monthlyRent)
    if (!monthlyRent.trim() || Number.isNaN(parsedRent) || parsedRent < 0) {
      setValidationError('Please enter a valid non-negative monthly rent amount.')
      return null
    }

    const parsedDeposit = securityDeposit.trim() ? Number(securityDeposit) : 0
    if (Number.isNaN(parsedDeposit) || parsedDeposit < 0) {
      setValidationError('Security deposit must be a valid non-negative amount.')
      return null
    }

    const parsedDueDay = Number(rentDueDay)
    if (!Number.isInteger(parsedDueDay) || parsedDueDay < 1 || parsedDueDay > 28) {
      setValidationError('Rent due day must be a whole number between 1 and 28.')
      return null
    }

    const agreementErr = validateAgreementDetailsForm(agreementDetails)
    if (agreementErr) {
      setValidationError(agreementErr)
      return null
    }

    return { parsedDueDay }
  }

  const handlePreview = async () => {
    setValidationError(null)
    setPreviewError(null)
    const validated = validateFields()
    if (!validated) return

    try {
      const res = await previewMutation.mutateAsync({
        property_id: propertyId,
        tenant_id: tenantId,
        ...(tenancyId ? { tenancy_id: tenancyId } : {}),
        start_date: startDate,
        end_date: endDate.trim() ? endDate.trim() : null,
        monthly_rent: monthlyRent.trim(),
        security_deposit: securityDeposit.trim() || '0.00',
        rent_due_day: validated.parsedDueDay,
        notes: notes.trim() ? notes.trim() : null,
        agreement_details: toAgreementDetailsPayload(agreementDetails),
      })
      setPreviewData(res.data ?? null)
      setHasPreviewedOnce(true)
    } catch (err: unknown) {
      setPreviewError(
        extractApiErrorMessage(err, 'Unable to generate agreement preview.')
      )
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setValidationError(null)

    const validated = validateFields()
    if (!validated) return

    await onSubmit({
      start_date: startDate,
      end_date: endDate.trim() ? endDate.trim() : null,
      monthly_rent: monthlyRent.trim(),
      security_deposit: securityDeposit.trim() || '0.00',
      rent_due_day: validated.parsedDueDay,
      notes: notes.trim() ? notes.trim() : null,
      agreement_details: toAgreementDetailsPayload(agreementDetails),
    })
  }

  const isBusy = isSubmitting || previewMutation.isPending
  const activeError = validationError || submitError

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="space-y-8">
      {activeError && <Alert variant="error">{activeError}</Alert>}

      {/* Unified Form Surface: Tenancy Terms + Agreement Details */}
      <div className="rounded-xl border border-[#E5E7EB] bg-white divide-y divide-[#E5E7EB]">
        {/* Section 1 — Tenancy Terms */}
        <section className="p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-10">
          <div className="lg:col-span-4 space-y-1">
            <h2 className="text-base font-medium text-[#111827]">Tenancy Terms</h2>
            <p className="text-xs text-[#6B7280] leading-relaxed">
              Lease dates, monthly rent, security deposit, and payment schedule.
            </p>
          </div>

          <div className="lg:col-span-8 grid grid-cols-1 sm:grid-cols-2 gap-x-5 gap-y-4">
            <Input
              id="proposal-start-date"
              type="date"
              label="Start Date"
              required
              value={startDate}
              onChange={(e) => {
                setStartDate(e.target.value)
                invalidatePreview()
              }}
              disabled={isBusy}
            />
            <Input
              id="proposal-end-date"
              type="date"
              label="End Date (Optional)"
              hint="Leave blank for open-ended."
              min={startDate || undefined}
              value={endDate}
              onChange={(e) => {
                setEndDate(e.target.value)
                invalidatePreview()
              }}
              disabled={isBusy}
            />

            <Input
              id="proposal-monthly-rent"
              type="number"
              min="0"
              step="0.01"
              label="Monthly Rent (₹)"
              required
              value={monthlyRent}
              onChange={(e) => {
                setMonthlyRent(e.target.value)
                invalidatePreview()
              }}
              disabled={isBusy}
            />
            <Input
              id="proposal-security-deposit"
              type="number"
              min="0"
              step="0.01"
              label="Security Deposit (₹)"
              value={securityDeposit}
              onChange={(e) => {
                setSecurityDeposit(e.target.value)
                invalidatePreview()
              }}
              disabled={isBusy}
            />

            <Input
              id="proposal-rent-due-day"
              type="number"
              min={1}
              max={28}
              step={1}
              label="Rent Due Day"
              hint="Day 1–28 of each month"
              required
              value={rentDueDay}
              onChange={(e) => {
                setRentDueDay(e.target.value)
                invalidatePreview()
              }}
              disabled={isBusy}
            />

            <div className="sm:col-span-2">
              <Textarea
                id="proposal-notes"
                label="Agreement Notes (Optional)"
                rows={3}
                value={notes}
                onChange={(e) => {
                  setNotes(e.target.value)
                  invalidatePreview()
                }}
                placeholder="Optional rental terms or move-in instructions..."
                disabled={isBusy}
              />
            </div>
          </div>
        </section>

        {/* Section 2 — Agreement Details */}
        <section className="p-6 sm:p-8 grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-10">
          <div className="lg:col-span-4 space-y-1">
            <h2 className="text-base font-medium text-[#111827]">Agreement Details</h2>
            <p className="text-xs text-[#6B7280] leading-relaxed">
              Optional party addresses, notice and lock-in periods, responsibilities, jurisdiction, and custom clauses.
            </p>
          </div>

          <div className="lg:col-span-8">
            <AgreementDetailsFields
              values={agreementDetails}
              onChange={(next) => {
                setAgreementDetails(next)
                invalidatePreview()
              }}
              disabled={isBusy}
              previewData={previewData}
              previewError={previewError}
              isPreviewLoading={previewMutation.isPending}
              onRequestPreview={() => void handlePreview()}
              defaultExpanded
              collapsible={false}
              hidePreviewButton
              hidePreviewOutput
            />
          </div>
        </section>
      </div>

      {/* Section 3 — Rental Agreement Document */}
      <section className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2 px-0.5">
          <div>
            <h2 className="text-base font-medium text-[#111827]">
              Rental Agreement
            </h2>
            <p className="text-xs text-[#6B7280] mt-0.5">
              {previewData
                ? `Server-generated agreement preview · Version ${previewData.version}`
                : hasPreviewedOnce
                  ? 'Inputs changed since the last preview. Refresh to review the updated agreement.'
                  : 'Generate the server-side rental agreement to review the complete document.'}
            </p>
          </div>
          {previewData ? (
            <span className="text-xs font-medium text-[#408A71]">
              Preview current
            </span>
          ) : hasPreviewedOnce ? (
            <span className="text-xs font-medium text-amber-700">
              Refresh required
            </span>
          ) : null}
        </div>

        {previewError && <Alert variant="error">{previewError}</Alert>}

        {previewData && previewData.missing_fields.length > 0 && (
          <Alert variant="info" title="Optional agreement details not provided">
            The agreement can still be sent, though the following optional details are currently blank:{' '}
            {previewData.missing_fields.join(', ')}.
          </Alert>
        )}

        {previewData ? (
          <RentalAgreementDocument
            snapshot={previewData.agreement_snapshot}
            agreementHtml={previewData.agreement_html}
          />
        ) : (
          !previewError && (
            <div className="rounded-xl border border-dashed border-[#D1D5DB] bg-[#FAFAFA] px-6 py-10 text-center text-xs sm:text-sm text-[#6B7280]">
              {hasPreviewedOnce
                ? 'Your edits invalidated the previous preview. Click "Preview Agreement" below to regenerate the document.'
                : 'Click "Preview Agreement" below to generate and review the complete rental agreement.'}
            </div>
          )
        )}
      </section>

      {/* Footer / Submission */}
      <div className="border-t border-[#E5E7EB] pt-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <p className="text-xs text-[#6B7280]">
          {previewData
            ? 'Review the agreement above, then submit the proposal to the tenant.'
            : 'Preview the agreement above before submitting, or submit directly to generate it on the server.'}
        </p>

        <div className="flex flex-col-reverse sm:flex-row items-stretch sm:items-center gap-2.5 shrink-0">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onCancel}
            disabled={isBusy}
          >
            Cancel
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void handlePreview()}
            isLoading={previewMutation.isPending}
            loadingText="Generating Preview..."
            disabled={isBusy}
          >
            Preview Agreement
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="sm"
            isLoading={isSubmitting}
            loadingText={loadingText}
            disabled={isBusy}
          >
            {submitLabel}
          </Button>
        </div>
      </div>
    </form>
  )
}

export default TenancyProposalForm

