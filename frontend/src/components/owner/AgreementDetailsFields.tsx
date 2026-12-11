import React, { useState } from 'react'
import { Alert, Button, Input, Textarea } from '../ui'
import { RentalAgreementDocument } from '../tenancy/RentalAgreementDocument'
import type { AgreementDetailsFormState } from '../../utils/tenancy'
import type {
  AgreementClause,
  AgreementPreviewData,
} from '../../types/leasing'

export interface AgreementDetailsFieldsProps {
  values: AgreementDetailsFormState
  onChange: (next: AgreementDetailsFormState) => void
  disabled?: boolean
  previewData: AgreementPreviewData | null
  previewError: string | null
  isPreviewLoading: boolean
  onRequestPreview: () => void
  defaultExpanded?: boolean
  collapsible?: boolean
  hidePreviewButton?: boolean
  hidePreviewOutput?: boolean
}

export const AgreementDetailsFields: React.FC<AgreementDetailsFieldsProps> = ({
  values,
  onChange,
  disabled = false,
  previewData,
  previewError,
  isPreviewLoading,
  onRequestPreview,
  defaultExpanded = false,
  collapsible = true,
  hidePreviewButton = false,
  hidePreviewOutput = false,
}) => {
  const [isExpanded, setIsExpanded] = useState(defaultExpanded || !collapsible)

  const updateField = <K extends keyof AgreementDetailsFormState>(
    key: K,
    val: AgreementDetailsFormState[K]
  ) => {
    onChange({ ...values, [key]: val })
  }

  const handleAddClause = () => {
    updateField('additionalClauses', [
      ...values.additionalClauses,
      { title: '', body: '' },
    ])
  }

  const handleUpdateClause = (
    idx: number,
    patch: Partial<AgreementClause>
  ) => {
    const next = values.additionalClauses.map((clause, i) =>
      i === idx ? { ...clause, ...patch } : clause
    )
    updateField('additionalClauses', next)
  }

  const handleRemoveClause = (idx: number) => {
    updateField(
      'additionalClauses',
      values.additionalClauses.filter((_, i) => i !== idx)
    )
  }

  const showFields = !collapsible || isExpanded

  return (
    <div className={collapsible ? 'space-y-3 border-t border-[#E5E7EB] pt-3.5' : 'space-y-4'}>
      {(collapsible || !hidePreviewButton) && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          {collapsible ? (
            <button
              type="button"
              onClick={() => setIsExpanded((prev) => !prev)}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[#374151] hover:text-[#111827] cursor-pointer"
            >
              <span>{isExpanded ? '▾' : '▸'}</span>
              <span>Agreement Details (Optional)</span>
            </button>
          ) : (
            <span />
          )}

          {!hidePreviewButton && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onRequestPreview}
              isLoading={isPreviewLoading}
              loadingText="Generating Preview..."
              disabled={disabled || isPreviewLoading}
            >
              Preview Agreement
            </Button>
          )}
        </div>
      )}

      {showFields && (
        <div
          className={
            collapsible
              ? 'space-y-3 rounded-xl border border-[#E5E7EB] bg-[#F9FAFB] p-3.5'
              : 'space-y-6'
          }
        >
          {/* Group 1: Party Addresses */}
          <div className={collapsible ? 'space-y-3' : 'space-y-3'}>
            {!collapsible && (
              <h3 className="text-xs font-medium uppercase tracking-wider text-[#6B7280]">
                Party Addresses
              </h3>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-5 gap-y-4">
              <Input
                label="Owner Residential Address"
                placeholder="Optional permanent address"
                value={values.ownerAddress}
                onChange={(e) => updateField('ownerAddress', e.target.value)}
                disabled={disabled}
              />
              <Input
                label="Tenant Residential Address"
                placeholder="Optional permanent address"
                value={values.tenantAddress}
                onChange={(e) => updateField('tenantAddress', e.target.value)}
                disabled={disabled}
              />
            </div>
          </div>

          {/* Group 2: Lease Conditions & Jurisdiction */}
          <div
            className={
              collapsible
                ? 'space-y-3'
                : 'space-y-4 pt-5 border-t border-[#F3F4F6]'
            }
          >
            {!collapsible && (
              <h3 className="text-xs font-medium uppercase tracking-wider text-[#6B7280]">
                Lease Conditions &amp; Responsibilities
              </h3>
            )}
            <div
              className={
                collapsible
                  ? 'grid grid-cols-1 sm:grid-cols-3 gap-3'
                  : 'grid grid-cols-1 sm:grid-cols-2 gap-x-5 gap-y-4'
              }
            >
              <Input
                type="number"
                min={0}
                max={365}
                step={1}
                label="Notice Period (Days)"
                placeholder="e.g. 30"
                value={values.noticePeriodDays}
                onChange={(e) => updateField('noticePeriodDays', e.target.value)}
                disabled={disabled}
              />
              <Input
                type="number"
                min={0}
                max={120}
                step={1}
                label="Lock-in Period (Months)"
                placeholder="e.g. 6"
                value={values.lockInMonths}
                onChange={(e) => updateField('lockInMonths', e.target.value)}
                disabled={disabled}
              />
              <Input
                label="Jurisdiction"
                placeholder="e.g. Bengaluru, Karnataka"
                value={values.jurisdiction}
                onChange={(e) => updateField('jurisdiction', e.target.value)}
                disabled={disabled}
              />
              <Input
                label="Late Payment Terms"
                placeholder="e.g. 5% grace fee after 5 days"
                value={values.lateFeeTerms}
                onChange={(e) => updateField('lateFeeTerms', e.target.value)}
                disabled={disabled}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-5 gap-y-4">
              <Textarea
                label="Maintenance Responsibilities"
                rows={2}
                placeholder="e.g. Minor repairs by tenant, structural by owner"
                value={values.maintenanceTerms}
                onChange={(e) => updateField('maintenanceTerms', e.target.value)}
                disabled={disabled}
              />
              <Textarea
                label="Utilities Responsibility"
                rows={2}
                placeholder="e.g. Electricity and water paid by tenant"
                value={values.utilityResponsibility}
                onChange={(e) =>
                  updateField('utilityResponsibility', e.target.value)
                }
                disabled={disabled}
              />
            </div>
          </div>

          {/* Group 3: Additional Clauses */}
          <div
            className={
              collapsible
                ? 'space-y-2'
                : 'space-y-3 pt-5 border-t border-[#F3F4F6]'
            }
          >
            <div className="flex items-center justify-between">
              <span
                className={
                  collapsible
                    ? 'text-xs font-medium text-[#374151]'
                    : 'text-xs font-medium uppercase tracking-wider text-[#6B7280]'
                }
              >
                Additional Clauses ({values.additionalClauses.length})
              </span>
              <button
                type="button"
                onClick={handleAddClause}
                disabled={disabled}
                className="text-xs font-medium text-[#408A71] hover:text-[#34745C] cursor-pointer disabled:opacity-50"
              >
                + Add Clause
              </button>
            </div>

            {values.additionalClauses.length === 0 && !collapsible && (
              <p className="text-xs text-[#6B7280]">
                No custom clauses added. Use &ldquo;+ Add Clause&rdquo; to include property-specific terms.
              </p>
            )}

            <div className={collapsible ? 'space-y-2' : 'divide-y divide-[#F3F4F6]'}>
              {values.additionalClauses.map((clause, idx) => (
                <div
                  key={idx}
                  className={
                    collapsible
                      ? 'rounded-lg border border-[#E5E7EB] bg-white p-2.5 space-y-2'
                      : 'py-3.5 first:pt-1 last:pb-0 space-y-2.5'
                  }
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex-1">
                      <Input
                        label={!collapsible ? `Clause ${idx + 1} Title` : undefined}
                        placeholder={`Clause #${idx + 1} title`}
                        value={clause.title}
                        onChange={(e) =>
                          handleUpdateClause(idx, { title: e.target.value })
                        }
                        disabled={disabled}
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => handleRemoveClause(idx)}
                      disabled={disabled}
                      className={`text-xs text-rose-600 hover:text-rose-700 shrink-0 cursor-pointer ${
                        !collapsible ? 'mt-5' : ''
                      }`}
                    >
                      Remove
                    </button>
                  </div>
                  <Textarea
                    label={!collapsible ? 'Clause Terms' : undefined}
                    rows={2}
                    placeholder="Clause terms..."
                    value={clause.body}
                    onChange={(e) =>
                      handleUpdateClause(idx, { body: e.target.value })
                    }
                    disabled={disabled}
                  />
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {!hidePreviewOutput && previewError && <Alert variant="error">{previewError}</Alert>}

      {!hidePreviewOutput && previewData && (
        <RentalAgreementDocument
          snapshot={previewData.agreement_snapshot}
          agreementHtml={previewData.agreement_html}
        />
      )}
    </div>
  )
}

export default AgreementDetailsFields

