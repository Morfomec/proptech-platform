import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import applicationService, { type PaginationParams } from '../services/application.service'
import tenancyService from '../services/tenancy.service'
import documentService from '../services/document.service'
import notificationService, { type NotificationListParams } from '../services/notification.service'
import { listingService } from '../services/listing.service'
import rentService from '../services/rent.service'
import { useAuth } from './useAuth'
import type {
  CreateApplicationPayload,
  WithdrawApplicationPayload,
} from '../types/leasing'
import type { UpdateDocumentPayload, UploadDocumentPayload } from '../types/document'
import type { PaginatedResponse } from '../types/api'

export const TENANT_QUERY_KEYS = {
  myApplications: ['tenant', 'applications'] as const,
  applicationDetail: (applicationId: string) =>
    ['tenant', 'applications', 'detail', applicationId] as const,
  myTenancies: ['tenant', 'tenancies'] as const,
  tenancyDetail: (tenancyId: string) =>
    ['tenant', 'tenancies', 'detail', tenancyId] as const,
  documents: ['tenant', 'documents'] as const,
  notifications: ['notifications'] as const,
  unreadCount: ['notifications', 'unread-count'] as const,
  savedProperties: ['saved-properties'] as const,
}

export function useMyApplications(params?: PaginationParams) {
  const { isAuthenticated, user } = useAuth()
  return useQuery({
    queryKey: [...TENANT_QUERY_KEYS.myApplications, params],
    queryFn: () => applicationService.getMyApplications(params),
    enabled: isAuthenticated && Boolean(user?.is_tenant),
    staleTime: 5_000,
    refetchInterval: 12_000, // Silently check application status transitions every 12s
    refetchIntervalInBackground: false,
  })
}

export function useApplicationDetail(applicationId?: string) {
  const { isAuthenticated, user } = useAuth()
  return useQuery({
    queryKey: TENANT_QUERY_KEYS.applicationDetail(applicationId ?? ''),
    queryFn: () => applicationService.getApplicationDetail(applicationId!),
    enabled: isAuthenticated && Boolean(user?.is_tenant) && Boolean(applicationId),
    staleTime: 5_000,
    refetchInterval: 10_000, // Check for approval/rejection decision every 10s
    refetchIntervalInBackground: false,
  })
}

export function useSubmitApplication() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: CreateApplicationPayload) =>
      applicationService.submitApplication(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.myApplications })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.notifications })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.unreadCount })
    },
  })
}

export function useWithdrawApplication() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      applicationId,
      payload,
    }: {
      applicationId: string
      payload?: WithdrawApplicationPayload
    }) => applicationService.withdrawApplication(applicationId, payload),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.myApplications })
      queryClient.invalidateQueries({
        queryKey: TENANT_QUERY_KEYS.applicationDetail(variables.applicationId),
      })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.notifications })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.unreadCount })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.myTenancies })
    },
  })
}

export function useMyTenancies(params?: PaginationParams) {
  const { isAuthenticated, user } = useAuth()
  return useQuery({
    queryKey: [...TENANT_QUERY_KEYS.myTenancies, params],
    queryFn: () => tenancyService.getMyTenancies(params),
    enabled: isAuthenticated && Boolean(user?.is_tenant),
    staleTime: 5_000,
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
  })
}

export function useTenancyDetail(tenancyId?: string) {
  const { isAuthenticated, user } = useAuth()
  return useQuery({
    queryKey: TENANT_QUERY_KEYS.tenancyDetail(tenancyId ?? ''),
    queryFn: () => tenancyService.getTenancyDetail(tenancyId!),
    enabled: isAuthenticated && Boolean(user?.is_tenant) && Boolean(tenancyId),
    staleTime: 5_000,
    refetchInterval: 10_000, // Check for terms changes or mutual confirmation
    refetchIntervalInBackground: false,
  })
}

export function useAcceptTenancyProposal() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (tenancyId: string) => tenancyService.acceptProposal(tenancyId),
    onSuccess: (_data, tenancyId) => {
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.myTenancies })
      queryClient.invalidateQueries({
        queryKey: TENANT_QUERY_KEYS.tenancyDetail(tenancyId),
      })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.myApplications })
      queryClient.invalidateQueries({ queryKey: ['owner', 'tenancies'] })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.notifications })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.unreadCount })
    },
  })
}

export function useRejectTenancyProposal() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      tenancyId,
      payload,
    }: {
      tenancyId: string
      payload?: { reason?: string }
    }) => tenancyService.rejectProposal(tenancyId, payload),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.myTenancies })
      queryClient.invalidateQueries({
        queryKey: TENANT_QUERY_KEYS.tenancyDetail(variables.tenancyId),
      })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.myApplications })
      queryClient.invalidateQueries({ queryKey: ['owner', 'tenancies'] })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.notifications })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.unreadCount })
    },
  })
}

export function useDocuments(params?: PaginationParams) {
  const { isAuthenticated } = useAuth()
  return useQuery({
    queryKey: [...TENANT_QUERY_KEYS.documents, params],
    queryFn: () => documentService.getDocuments(params),
    enabled: isAuthenticated,
    staleTime: 30_000,
  })
}

export interface UploadDocumentVariables {
  payload: UploadDocumentPayload
  onUploadProgress?: (percent: number) => void
}

export function useUploadDocument() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (variables: UploadDocumentVariables | UploadDocumentPayload) => {
      if ('payload' in variables) {
        return documentService.uploadDocument(
          variables.payload,
          variables.onUploadProgress
        )
      }
      return documentService.uploadDocument(variables)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.documents })
      queryClient.invalidateQueries({ queryKey: ['owner', 'documents'] })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.notifications })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.unreadCount })
    },
  })
}

export interface UpdateDocumentVariables {
  documentId: string
  payload: UpdateDocumentPayload
  onUploadProgress?: (percent: number) => void
}

export function useUpdateDocument() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ documentId, payload, onUploadProgress }: UpdateDocumentVariables) =>
      documentService.updateDocument(documentId, payload, onUploadProgress),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.documents })
      queryClient.invalidateQueries({ queryKey: ['owner', 'documents'] })
    },
  })
}

export function useSavedPropertiesCount() {
  const { isAuthenticated } = useAuth()
  return useQuery({
    queryKey: TENANT_QUERY_KEYS.savedProperties,
    queryFn: () => listingService.getSavedProperties({ page: 1, page_size: 1 }),
    enabled: isAuthenticated,
    staleTime: 30_000,
  })
}

export function useNotifications(params?: NotificationListParams) {
  const { isAuthenticated } = useAuth()
  return useQuery({
    queryKey: [...TENANT_QUERY_KEYS.notifications, params],
    queryFn: () => notificationService.getNotifications(params),
    enabled: isAuthenticated,
    staleTime: 5_000,
    refetchInterval: 15_000, // Background sync recent notification items every 15 seconds
    refetchIntervalInBackground: false,
  })
}

export function useUnreadNotificationCount() {
  const { isAuthenticated } = useAuth()
  return useQuery({
    queryKey: TENANT_QUERY_KEYS.unreadCount,
    queryFn: () => notificationService.getUnreadCount(),
    enabled: isAuthenticated,
    staleTime: 5_000,
    refetchInterval: 10_000, // Poll for incoming unread notifications every 10 seconds
    refetchIntervalInBackground: false,
  })
}

export function useMarkNotificationRead() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (notificationId: string) => notificationService.markAsRead(notificationId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.notifications })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.unreadCount })
    },
  })
}

export function useMarkAllNotificationsRead() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => notificationService.markAllAsRead(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.notifications })
      queryClient.invalidateQueries({ queryKey: TENANT_QUERY_KEYS.unreadCount })
    },
  })
}

const LEDGER_PAGE_SIZE = 100
const MAX_LEDGER_PAGES = 100

/**
 * Retrieve all pages from a paginated endpoint using existing pagination metadata,
 * deduplicating by record ID and guarding against infinite loops.
 */
async function fetchAllPaginatedPages<T extends { id: string }>(
  fetchPage: (page: number, pageSize: number) => Promise<PaginatedResponse<T>>
): Promise<PaginatedResponse<T>> {
  const seenIds = new Set<string>()
  const allResults: T[] = []
  let firstResponse: PaginatedResponse<T> | null = null
  let lastResponse: PaginatedResponse<T> | null = null

  for (let page = 1; page <= MAX_LEDGER_PAGES; page += 1) {
    const res = await fetchPage(page, LEDGER_PAGE_SIZE)
    lastResponse = res
    if (!firstResponse) {
      firstResponse = res
    }
    const items = res.results ?? []
    let addedOnPage = 0
    for (const item of items) {
      if (!seenIds.has(item.id)) {
        seenIds.add(item.id)
        allResults.push(item)
        addedOnPage += 1
      }
    }

    if (!res.next || items.length === 0 || addedOnPage === 0) {
      break
    }
    if (typeof res.count === 'number' && allResults.length >= res.count) {
      break
    }
  }

  if (lastResponse?.next) {
    throw new Error(
      `Pagination limit (${MAX_LEDGER_PAGES} pages) reached with remaining records; unable to load complete ledger.`
    )
  }

  return {
    ...(firstResponse ?? {
      success: true,
      message: 'Data retrieved successfully.',
      count: 0,
      next: null,
      previous: null,
      results: [],
      data: [],
    }),
    count: firstResponse?.count ?? allResults.length,
    next: null,
    previous: null,
    results: allResults,
    data: allResults,
  }
}

/**
 * Hook to retrieve all rent charges for a tenant's tenancy or across all tenancies.
 */
export function useTenantRentCharges(tenancyId?: string) {
  const { isAuthenticated, user } = useAuth()
  return useQuery({
    queryKey: ['tenant', 'rent', 'charges', tenancyId ?? 'all'],
    queryFn: () =>
      fetchAllPaginatedPages((page, page_size) =>
        rentService.getRentCharges({
          ...(tenancyId ? { tenancy_id: tenancyId } : {}),
          role: 'tenant',
          page,
          page_size,
        })
      ),
    enabled: isAuthenticated && Boolean(user?.is_tenant),
    staleTime: 30_000,
  })
}

/**
 * Hook to retrieve all payment records for a tenant's tenancy or across all tenancies.
 */
export function useTenantPayments(tenancyId?: string) {
  const { isAuthenticated, user } = useAuth()
  return useQuery({
    queryKey: ['tenant', 'rent', 'payments', tenancyId ?? 'all'],
    queryFn: () =>
      fetchAllPaginatedPages((page, page_size) =>
        rentService.getPayments({
          ...(tenancyId ? { tenancy_id: tenancyId } : {}),
          role: 'tenant',
          page,
          page_size,
        })
      ),
    enabled: isAuthenticated && Boolean(user?.is_tenant),
    staleTime: 30_000,
  })
}

/**
 * Hook to retrieve all refund records for a tenant's leased tenancies.
 */
export function useTenantRefunds(tenancyId?: string) {
  const { isAuthenticated, user } = useAuth()
  return useQuery({
    queryKey: ['tenant', 'rent', 'refunds', tenancyId ?? 'all'],
    queryFn: () =>
      fetchAllPaginatedPages((page, page_size) =>
        rentService.getRefunds({
          ...(tenancyId ? { tenancy_id: tenancyId } : {}),
          role: 'tenant',
          page,
          page_size,
        })
      ),
    enabled: isAuthenticated && Boolean(user?.is_tenant),
    staleTime: 30_000,
  })
}

/**
 * Hook to retrieve read-only security deposit position for a tenant's tenancy or across all tenancies.
 */
export function useTenantSecurityDeposits(tenancyId?: string) {
  const { isAuthenticated, user } = useAuth()
  return useQuery({
    queryKey: ['tenant', 'rent', 'security-deposits', tenancyId ?? 'all'],
    queryFn: () =>
      rentService.getSecurityDeposits({
        ...(tenancyId ? { tenancy_id: tenancyId } : {}),
        role: 'tenant',
      }),
    select: (res) => res.data,
    enabled: isAuthenticated && Boolean(user?.is_tenant),
    staleTime: 30_000,
  })
}



