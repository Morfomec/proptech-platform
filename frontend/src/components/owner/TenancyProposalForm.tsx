import React, { useState } from 'react'
import { Alert, Button, Input, Modal, Textarea } from '../ui'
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
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [isPreviewModalOpen, setIsPreviewModalOpen] = useState(false)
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
      setIsPreviewModalOpen(true)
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
    <>
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-6">
        {activeError && <Alert variant="error">{activeError}</Alert>}
        {previewError && <Alert variant="error">{previewError}</Alert>}

      {/* Unified Form Surface: Tenancy Terms + Agreement Details */}
      <div className="rounded-xl border border-[#D1D5DB] bg-white divide-y divide-[#E5E7EB]">
        {/* Section 1 — Tenancy Terms */}
        <section className="p-5 sm:p-6 space-y-5">
          <div className="border-b border-[#E5E7EB] pb-3">
            <h2 className="text-base font-medium text-[#111827]">Tenancy Terms</h2>
            <p className="text-xs text-[#6B7280] mt-0.5">
              Lease dates, monthly rent, security deposit, and payment schedule.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-4 gap-y-4">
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

            <div className="sm:col-span-2 lg:col-span-3">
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
        <section className="p-5 sm:p-6 space-y-5">
          <div className="border-b border-[#E5E7EB] pb-3">
            <h2 className="text-base font-medium text-[#111827]">Agreement Details</h2>
            <p className="text-xs text-[#6B7280] mt-0.5">
              Optional party addresses, notice and lock-in periods, responsibilities, jurisdiction, and custom clauses.
            </p>
          </div>

          <div>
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

        {/* Form Footer / Actions */}
        <div className="bg-[#F9FAFB] px-5 sm:px-6 py-4 rounded-b-xl flex flex-col-reverse sm:flex-row items-stretch sm:items-center justify-end gap-3">
          <div className="flex flex-col-reverse sm:flex-row items-stretch sm:items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={onCancel}
              disabled={isBusy}
              className="inline-flex items-center justify-center rounded-xl border border-[#D1D5DB] bg-white px-5 py-2.5 text-sm font-medium text-[#374151] hover:bg-[#F3F4F6] hover:border-[#9CA3AF] hover:text-[#111827] transition-colors cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed"
            >
              Cancel
            </button>
            <Button
              type="button"
              variant="outline"
              size="md"
              onClick={() => void handlePreview()}
              isLoading={previewMutation.isPending}
              loadingText="Generating Preview..."
              disabled={isBusy}
              className="rounded-xl px-5 py-2.5 font-medium"
            >
              Preview Agreement
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="md"
              isLoading={isSubmitting}
              loadingText={loadingText}
              disabled={isBusy}
              className="rounded-xl px-6 py-2.5 font-medium shadow-sm"
            >
              {submitLabel}
            </Button>
          </div>
        </div>
      </div>
    </form>

    <Modal
      open={isPreviewModalOpen && Boolean(previewData)}
      onClose={() => setIsPreviewModalOpen(false)}
      title={
        previewData
          ? `Rental Agreement Preview · Version ${previewData.version}`
          : 'Rental Agreement Preview'
      }
      size="xl"
    >
      {previewData && (
        <div className="space-y-4">
          {previewData.missing_fields.length > 0 && (
            <Alert variant="info" title="Optional agreement details not provided">
              The agreement can still be sent, though the following optional details are currently blank:{' '}
              {previewData.missing_fields.join(', ')}.
            </Alert>
          )}

          <RentalAgreementDocument
            snapshot={previewData.agreement_snapshot}
            agreementHtml={previewData.agreement_html}
          />

          <div className="flex items-center justify-end gap-3 pt-2">
            <Button
              type="button"
              variant="outline"
              size="md"
              onClick={() => setIsPreviewModalOpen(false)}
            >
              Close
            </Button>
            <Button
              type="button"
              variant="primary"
              size="md"
              isLoading={isSubmitting}
              loadingText={loadingText}
              disabled={isBusy}
              onClick={() => {
                setIsPreviewModalOpen(false)
                void handleSubmit({
                  preventDefault: () => {},
                } as React.FormEvent)
              }}
            >
              {submitLabel}
            </Button>
          </div>
        </div>
      )}
    </Modal>
  </>
  )
}

export default TenancyProposalForm

