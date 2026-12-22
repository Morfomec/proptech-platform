import React, { useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Alert, Button, Skeleton, useToast } from '../../components/ui'
import { ContextualChatPanel } from '../../components/chat/ContextualChatPanel'
import { useConversationUnreadCount } from '../../hooks/useChat'
import {
  TenancyProposalForm,
  type TenancyProposalSubmitPayload,
} from '../../components/owner/TenancyProposalForm'
import { useOwnerApplicationDetail } from '../../hooks/useOwnerApplications'
import { useOwnerListings } from '../../hooks/useOwnerListings'
import { useCreateTenancy } from '../../hooks/useOwnerTenancies'
import {
  extractApiErrorMessage,
  getApplicationStatusMeta,
} from '../../utils/application'
import { getMediaUrl } from '../../utils/imageUrl'
import { createEmptyAgreementDetailsState } from '../../utils/tenancy'
import type { ApplicationListItem } from '../../types/leasing'
import type { PublicListingItem } from '../../types/listing'

function getTodayIsoDate(): string {
  return new Date().toISOString().slice(0, 10)
}

interface CreateTenancyLocationState {
  application?: ApplicationListItem
  listing?: PublicListingItem | null
}

/**
 * CreateTenancyPage
 * Dedicated owner page for creating a tenancy proposal and reviewing the
 * server-generated rental agreement at `/app/owner/applications/:applicationId/create-tenancy`.
 */
export const CreateTenancyPage: React.FC = () => {
  const { applicationId } = useParams<{ applicationId: string }>()
  const navigate = useNavigate()
  const location = useLocation()
  const { addToast } = useToast()

  const locationState = (location.state as CreateTenancyLocationState | null) ?? null

  const {
    data: applicationResponse,
    isLoading: isApplicationLoading,
    isError: isApplicationError,
    refetch: refetchApplication,
  } = useOwnerApplicationDetail(applicationId)

  const {
    data: ownerListingsData,
    isLoading: isListingsLoading,
  } = useOwnerListings({ page: 1, page_size: 100 })

  const createMutation = useCreateTenancy()
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [isChatOpen, setIsChatOpen] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1024 : true
  )

  const application = applicationResponse?.data ?? locationState?.application ?? null

  const matchedListing = useMemo(() => {
    if (!application) return locationState?.listing ?? null
    const found = (ownerListingsData?.results ?? []).find(
      (l) => l.id === application.listing
    )
    return found ?? locationState?.listing ?? null
  }, [application, ownerListingsData, locationState?.listing])

  const preCheckPropertyId =
    application?.property_id ||
    matchedListing?.property_id ||
    matchedListing?.property?.id

  const chatUnreadCount = useConversationUnreadCount({
    propertyId: preCheckPropertyId,
    counterpartId: application?.applicant,
    role: 'owner',
    enabled: !isChatOpen,
  })

  const isInitialLoading =
    (!application && isApplicationLoading) ||
    (Boolean(application) && !matchedListing && isListingsLoading)

  if (isInitialLoading) {
    return (
      <div className="max-w-[1200px] mx-auto space-y-5 pb-10">
        <Skeleton className="h-4 w-64" />
        <Skeleton className="h-28 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
        <Skeleton className="h-72 w-full rounded-xl" />
      </div>
    )
  }

  if (isApplicationError || !application) {
    return (
      <div className="max-w-[1200px] mx-auto space-y-5 pb-10">
        <Alert variant="error" title="Application unavailable">
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <span>
              We couldn&apos;t load this application. It may not exist or you do not own the associated property.
            </span>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => void refetchApplication()}>
                Retry
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => navigate('/app/owner/applications')}
              >
                Back to Applications
              </Button>
            </div>
          </div>
        </Alert>
      </div>
    )
  }

  const applicantName = application.applicant_name || 'Applicant'
  const propertyId =
    application.property_id || matchedListing?.property_id || matchedListing?.property?.id
  const propertyTitle =
    application.property_title || application.listing_title || 'Property'
  const propertyImageUrl =
    application.property_image_url || matchedListing?.property?.primary_image_url
  const propertyLocation = [
    matchedListing?.property?.locality,
    matchedListing?.property?.city,
    matchedListing?.property?.state,
  ]
    .filter(Boolean)
    .join(', ')

  const statusMeta = getApplicationStatusMeta(application.status)

  if (application.tenancy_id) {
    return (
      <div className="max-w-[1200px] mx-auto space-y-5 pb-10">
        <nav aria-label="Breadcrumb" className="text-xs sm:text-sm text-[#6B7280] flex items-center gap-1.5">
          <Link to="/app/owner/applications" className="hover:text-[#408A71] transition-colors">
            Applications
          </Link>
          <span className="text-[#9CA3AF]">/</span>
          <Link
            to={`/app/owner/applications/${application.id}`}
            className="hover:text-[#408A71] transition-colors"
          >
            {applicantName}
          </Link>
          <span className="text-[#9CA3AF]">/</span>
          <span className="text-[#111827] font-medium">Create Tenancy</span>
        </nav>

        <Alert variant="info" title="Tenancy already created">
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <span>
              A tenancy proposal has already been created from this application.
            </span>
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => navigate(`/app/owner/applications/${application.id}`)}
              >
                Back to Application
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => navigate(`/app/owner/tenancies/${application.tenancy_id}`)}
              >
                View Tenancy
              </Button>
            </div>
          </div>
        </Alert>
      </div>
    )
  }

  if (application.status !== 'approved') {
    return (
      <div className="max-w-[1200px] mx-auto space-y-5 pb-10">
        <nav aria-label="Breadcrumb" className="text-xs sm:text-sm text-[#6B7280] flex items-center gap-1.5">
          <Link to="/app/owner/applications" className="hover:text-[#408A71] transition-colors">
            Applications
          </Link>
          <span className="text-[#9CA3AF]">/</span>
          <Link
            to={`/app/owner/applications/${application.id}`}
            className="hover:text-[#408A71] transition-colors"
          >
            {applicantName}
          </Link>
          <span className="text-[#9CA3AF]">/</span>
          <span className="text-[#111827] font-medium">Create Tenancy</span>
        </nav>

        <Alert variant="warning" title="Application not approved">
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <span>
              Only approved applications can be converted into a tenancy proposal. Current status:{' '}
              <span className="font-medium">{statusMeta.label}</span>.
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => navigate(`/app/owner/applications/${application.id}`)}
            >
              Back to Application
            </Button>
          </div>
        </Alert>
      </div>
    )
  }

  if (!propertyId) {
    return (
      <div className="max-w-[1200px] mx-auto space-y-5 pb-10">
        <Alert variant="error" title="Property information unavailable">
          <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
            <span>
              We could not resolve the property associated with this application. Please return to the application and try again.
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => navigate(`/app/owner/applications/${application.id}`)}
            >
              Back to Application
            </Button>
          </div>
        </Alert>
      </div>
    )
  }

  const handleSubmit = async (payload: TenancyProposalSubmitPayload) => {
    setSubmitError(null)
    try {
      const response = await createMutation.mutateAsync({
        property_id: propertyId,
        tenant_id: application.applicant,
        application_id: application.id,
        ...payload,
      })

      addToast({
        title: 'Tenancy Proposal Sent',
        description: `Tenancy terms proposed to ${applicantName}. The tenancy will await tenant approval before activation.`,
        variant: 'success',
      })

      const createdId = response.data?.id
      if (createdId) {
        navigate(`/app/owner/tenancies/${createdId}`)
      } else {
        navigate('/app/owner/tenancies')
      }
    } catch (err: unknown) {
      setSubmitError(
        extractApiErrorMessage(
          err,
          'Could not create tenancy. Please check the dates and terms and try again.'
        )
      )
    }
  }

  return (
    <div className="w-full space-y-6 pb-10">
      {/* Breadcrumb */}
      <nav aria-label="Breadcrumb" className="text-xs sm:text-sm font-normal text-[#6B7280] flex items-center gap-1.5 flex-wrap">
        <Link to="/app/owner/applications" className="hover:text-[#408A71] transition-colors">
          Applications
        </Link>
        <span className="text-[#9CA3AF]">/</span>
        <Link
          to={`/app/owner/applications/${application.id}`}
          className="hover:text-[#408A71] transition-colors"
        >
          {applicantName}
        </Link>
        <span className="text-[#9CA3AF]">/</span>
        <span className="text-[#111827] font-medium">Create Tenancy</span>
      </nav>

      {/* Page Title & Compact Context Strip */}
      <header className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-xl sm:text-2xl font-medium tracking-tight text-[#111827] mb-0">
              Create Tenancy Proposal
            </h1>
            <p className="text-xs sm:text-sm text-[#6B7280] mt-1">
              Configure lease terms, optional agreement details, and review the server-generated agreement before sending.
            </p>
          </div>

          {application.applicant && (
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
              <span>{isChatOpen ? 'Hide Chat' : 'Chat with Applicant'}</span>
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
              {propertyImageUrl ? (
                <img
                  src={getMediaUrl(propertyImageUrl)}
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
              {propertyLocation && (
                <p className="text-xs text-[#6B7280] truncate">{propertyLocation}</p>
              )}
            </div>
          </div>

          <div className="sm:text-right shrink-0 border-t sm:border-t-0 pt-2.5 sm:pt-0 border-[#F3F4F6]">
            <p className="text-[11px] font-normal text-[#6B7280]">Applicant / Tenant</p>
            <p className="text-sm font-medium text-[#111827]">{applicantName}</p>
          </div>
        </div>
      </header>

      {/* Main Proposal Form + Contextual Chat */}
      <div
        className={
          isChatOpen && application.applicant
            ? 'lg:grid lg:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[minmax(0,1fr)_380px] lg:items-start gap-6'
            : 'max-w-[960px] mx-auto space-y-6'
        }
      >
        <div className="min-w-0">
          <TenancyProposalForm
            key={`${application.id}-${matchedListing?.id ?? 'no-listing'}`}
            initialValues={{
              startDate: matchedListing?.available_from || getTodayIsoDate(),
              endDate: '',
              monthlyRent: matchedListing?.monthly_rent ? String(matchedListing.monthly_rent) : '',
              securityDeposit: matchedListing?.security_deposit
                ? String(matchedListing.security_deposit)
                : '0.00',
              rentDueDay: '1',
              notes: '',
              agreementDetails: createEmptyAgreementDetailsState(),
            }}
            propertyId={propertyId}
            tenantId={application.applicant}
            submitLabel="Send Tenancy Proposal"
            loadingText="Sending Proposal..."
            isSubmitting={createMutation.isPending}
            submitError={submitError}
            onSubmit={handleSubmit}
            onCancel={() => navigate(`/app/owner/applications/${application.id}`)}
          />
        </div>

        {application.applicant && (
          <ContextualChatPanel
            propertyId={propertyId}
            propertyTitle={propertyTitle}
            counterpartId={application.applicant}
            counterpartName={applicantName}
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

export default CreateTenancyPage

