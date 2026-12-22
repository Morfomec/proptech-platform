import React, { useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Alert, Button, Skeleton, useToast } from '../../components/ui'
import { ContextualChatPanel } from '../../components/chat/ContextualChatPanel'
import { useConversationUnreadCount } from '../../hooks/useChat'
import {
  TenancyProposalForm,
  type TenancyProposalSubmitPayload,
} from '../../components/owner/TenancyProposalForm'
import {
  useOwnerTenancyDetail,
  useUpdateTenancyTerms,
} from '../../hooks/useOwnerTenancies'
import { extractApiErrorMessage } from '../../utils/application'
import { getMediaUrl } from '../../utils/imageUrl'
import {
  fromAgreementDetailsPayload,
  getOwnerTenancyStatusMeta,
} from '../../utils/tenancy'

/**
 * EditTenancyProposalPage
 * Dedicated owner page for editing/revising a tenancy proposal and reviewing
 * the updated server-generated rental agreement at `/app/owner/tenancies/:tenancyId/edit`.
 */
export const EditTenancyProposalPage: React.FC = () => {
  const { tenancyId } = useParams<{ tenancyId: string }>()
  const navigate = useNavigate()
  const { addToast } = useToast()

  const {
    data: tenancyResponse,
    isLoading,
    isError,
    refetch,
  } = useOwnerTenancyDetail(tenancyId)

  const updateMutation = useUpdateTenancyTerms()
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [isChatOpen, setIsChatOpen] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1024 : true
  )

  const tenancy = tenancyResponse?.data

  const latestTerms = useMemo(() => {
    if (!tenancy?.terms_history?.length) return undefined
    return [...tenancy.terms_history].sort((a, b) => b.version - a.version)[0]
  }, [tenancy])

  const chatUnreadCount = useConversationUnreadCount({
    propertyId: tenancy?.property_id,
    counterpartId: tenancy?.tenant_id,
    role: 'owner',
    enabled: !isChatOpen,
  })

  if (isLoading) {
    return (
      <div className="max-w-[1200px] mx-auto space-y-5 pb-10">
        <Skeleton className="h-4 w-64" />
        <Skeleton className="h-28 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
        <Skeleton className="h-72 w-full rounded-xl" />
      </div>
    )
  }

  if (isError || !tenancy) {
    return (
      <div className="max-w-[1200px] mx-auto space-y-5 pb-10">
        <Alert variant="error" title="Tenancy unavailable">
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <span>
              We couldn&apos;t load this tenancy. It may not exist or you do not own the associated property.
            </span>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => void refetch()}>
                Retry
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => navigate('/app/owner/tenancies')}
              >
                Back to Tenancies
              </Button>
            </div>
          </div>
        </Alert>
      </div>
    )
  }

  const propertyTitle = tenancy.property_title || 'Property Tenancy'
  const tenantName = tenancy.tenant_name || 'Tenant'
  const statusMeta = getOwnerTenancyStatusMeta(tenancy.status)

  const isEditable =
    tenancy.status === 'pending' ||
    tenancy.status === 'confirmed' ||
    tenancy.status === 'rejected'

  if (!isEditable) {
    return (
      <div className="max-w-[1200px] mx-auto space-y-5 pb-10">
        <nav
          aria-label="Breadcrumb"
          className="text-xs sm:text-sm font-normal text-[#6B7280] flex items-center gap-1.5 flex-wrap"
        >
          <Link to="/app/owner/tenancies" className="hover:text-[#408A71] transition-colors">
            Tenancies
          </Link>
          <span className="text-[#9CA3AF]">/</span>
          <Link
            to={`/app/owner/tenancies/${tenancy.id}`}
            className="hover:text-[#408A71] transition-colors"
          >
            {propertyTitle}
          </Link>
          <span className="text-[#9CA3AF]">/</span>
          <span className="text-[#111827] font-medium">Edit Proposal</span>
        </nav>

        <Alert variant="info" title="Proposal cannot be edited">
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <span>
              Tenancy terms can only be edited while the tenancy is Pending, Confirmed, or Rejected. Current status:{' '}
              <span className="font-medium">{statusMeta.label}</span>.
            </span>
            <Button
              variant="primary"
              size="sm"
              onClick={() => navigate(`/app/owner/tenancies/${tenancy.id}`)}
            >
              Back to Tenancy
            </Button>
          </div>
        </Alert>
      </div>
    )
  }

  const pageTitle =
    tenancy.status === 'confirmed'
      ? 'Edit Agreed Tenancy Terms'
      : tenancy.status === 'rejected'
        ? 'Revise & Resubmit Proposal'
        : 'Edit Tenancy Proposal'

  const submitLabel =
    tenancy.status === 'confirmed'
      ? 'Save & Request Re-acceptance'
      : tenancy.status === 'rejected'
        ? 'Update Terms & Resubmit'
        : 'Save & Update Proposal'

  const handleSubmit = async (payload: TenancyProposalSubmitPayload) => {
    setSubmitError(null)
    try {
      await updateMutation.mutateAsync({
        tenancyId: tenancy.id,
        payload,
      })

      addToast({
        title: 'Tenancy Terms Updated',
        description:
          'Revised terms have been submitted. The tenant has been notified to review and accept the updated proposal.',
        variant: 'success',
      })

      navigate(`/app/owner/tenancies/${tenancy.id}`)
    } catch (err: unknown) {
      setSubmitError(
        extractApiErrorMessage(
          err,
          'Could not update tenancy terms. Please check the values and try again.'
        )
      )
    }
  }

  const canShowChat = Boolean(tenancy.property_id && tenancy.tenant_id)

  return (
    <div className="w-full space-y-6 pb-10">
      {/* Breadcrumb */}
      <nav
        aria-label="Breadcrumb"
        className="text-xs sm:text-sm font-normal text-[#6B7280] flex items-center gap-1.5 flex-wrap"
      >
        <Link to="/app/owner/tenancies" className="hover:text-[#408A71] transition-colors">
          Tenancies
        </Link>
        <span className="text-[#9CA3AF]">/</span>
        <Link
          to={`/app/owner/tenancies/${tenancy.id}`}
          className="hover:text-[#408A71] transition-colors"
        >
          {propertyTitle}
        </Link>
        <span className="text-[#9CA3AF]">/</span>
        <span className="text-[#111827] font-medium">Edit Proposal</span>
      </nav>

      {/* Page Title & Compact Context Strip */}
      <header className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-xl sm:text-2xl font-medium tracking-tight text-[#111827] mb-0">
              {pageTitle}
            </h1>
            <p className="text-xs sm:text-sm text-[#6B7280] mt-1">
              Update the tenancy terms or agreement details, preview the new agreement version, and send it to the tenant for approval.
            </p>
          </div>

          {canShowChat && (
            <button
              type="button"
              onClick={() => setIsChatOpen((prev) => !prev)}
              className="shrink-0 inline-flex items-center justify-center gap-2 rounded-xl border border-[#D1D5DB] bg-white px-4 py-2 text-sm font-semibold text-[#111827] hover:bg-[#F3F4F6] hover:border-[#9CA3AF] transition-colors cursor-pointer"
            >
              <svg
                xmlns="http://www.w3.org/2000/svg"
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
                className="text-[#408A71]"
              >
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
              </svg>
              <span>{isChatOpen ? 'Hide Chat' : 'Chat with Tenant'}</span>
              {!isChatOpen && chatUnreadCount > 0 && (
                <span className="inline-flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[#DC2626] px-1.5 text-[11px] font-medium leading-none text-white tabular-nums">
                  {chatUnreadCount > 99 ? '99+' : chatUnreadCount}
                </span>
              )}
            </button>
          )}
        </div>

        <div className="rounded-xl border border-[#D1D5DB] bg-white px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="w-12 h-12 rounded-lg shrink-0 overflow-hidden border border-[#E5E7EB] bg-[#F9FAFB] flex items-center justify-center">
              {tenancy.property_image_url ? (
                <img
                  src={getMediaUrl(tenancy.property_image_url)}
                  alt={propertyTitle}
                  className="w-full h-full object-cover object-center"
                />
              ) : (
                <svg className="w-5 h-5 text-[#9CA3AF]" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth="1.6">
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4"
                  />
                </svg>
              )}
            </div>

            <div className="min-w-0">
              <p className="text-sm font-medium text-[#111827] truncate">
                {propertyTitle}
              </p>
              {tenancy.property_address && (
                <p className="text-xs text-[#6B7280] truncate">{tenancy.property_address}</p>
              )}
            </div>
          </div>

          <div className="sm:text-right shrink-0 border-t sm:border-t-0 pt-2.5 sm:pt-0 border-[#F3F4F6]">
            <p className="text-[11px] font-normal text-[#6B7280]">Tenant</p>
            <p className="text-sm font-medium text-[#111827]">
              {tenantName}
              {tenancy.tenant_email ? ` · ${tenancy.tenant_email}` : ''}
            </p>
          </div>
        </div>
      </header>

      {/* Status-specific lifecycle notices */}
      {tenancy.status === 'confirmed' && (
        <Alert variant="warning" title="Tenant re-acceptance required">
          This tenancy was previously accepted by {tenantName}. Saving any updated terms creates a new proposal version, resets the tenancy status back to{' '}
          <span className="font-medium">Pending Approval</span>, and requires {tenantName} to accept again before you can activate move-in.
        </Alert>
      )}

      {tenancy.status === 'rejected' && (
        <Alert variant="info" title="Revising declined proposal">
          {tenancy.rejection_reason
            ? `Previous decline reason: "${tenancy.rejection_reason}". Saving sends a new proposal version for tenant review.`
            : 'Saving sends a new proposal version to the tenant for review and acceptance.'}
        </Alert>
      )}

      {/* Main Proposal Form + Contextual Chat */}
      <div
        className={
          isChatOpen && canShowChat
            ? 'lg:grid lg:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[minmax(0,1fr)_380px] lg:items-start gap-6'
            : 'max-w-[960px] mx-auto space-y-6'
        }
      >
        <div className="min-w-0">
          <TenancyProposalForm
            key={`${tenancy.id}-${tenancy.updated_at}`}
            initialValues={{
              startDate: tenancy.start_date || '',
              endDate: tenancy.end_date || '',
              monthlyRent: tenancy.monthly_rent ? String(tenancy.monthly_rent) : '',
              securityDeposit: tenancy.security_deposit ? String(tenancy.security_deposit) : '0.00',
              rentDueDay: tenancy.rent_due_day ? String(tenancy.rent_due_day) : '1',
              notes: tenancy.notes || '',
              agreementDetails: fromAgreementDetailsPayload(latestTerms?.agreement_details),
            }}
            propertyId={tenancy.property_id}
            tenantId={tenancy.tenant_id}
            tenancyId={tenancy.id}
            submitLabel={submitLabel}
            loadingText="Updating Proposal..."
            isSubmitting={updateMutation.isPending}
            submitError={submitError}
            onSubmit={handleSubmit}
            onCancel={() => navigate(`/app/owner/tenancies/${tenancy.id}`)}
          />
        </div>

        {canShowChat && (
          <ContextualChatPanel
            propertyId={tenancy.property_id}
            propertyTitle={propertyTitle}
            counterpartId={tenancy.tenant_id}
            counterpartName={tenantName}
            role="owner"
            isOpen={isChatOpen}
            onToggle={() => setIsChatOpen((prev) => !prev)}
            mode="responsive"
          />
        )}
      </div>
    </div>
  )
}

export default EditTenancyProposalPage

