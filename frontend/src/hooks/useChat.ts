import axios from 'axios'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query'
import chatService, { buildConversationWebSocketUrl } from '../services/chat.service'
import type { ApiResponse } from '../types/api'
import type {
  ChatMessage,
  ChatReadEventData,
  ChatRole,
  ChatWebSocketEvent,
  ConversationListParams,
  ConversationSummary,
  CreateConversationPayload,
} from '../types/chat'
import { useAuth } from './useAuth'

export const CHAT_QUERY_KEYS = {
  all: ['chat'] as const,
  conversations: () => ['chat', 'conversations'] as const,
  conversationsList: (params?: ConversationListParams) =>
    ['chat', 'conversations', params ?? {}] as const,
  conversation: (conversationId: string) =>
    ['chat', 'conversation', conversationId] as const,
  messages: (conversationId: string) =>
    ['chat', 'messages', conversationId] as const,
}

export interface ConversationMessagesWindow {
  messages: ChatMessage[]
  earliestLoadedPage: number
  totalCount: number
  pageSize: number
}

const TERMINAL_WS_CLOSE_CODES = new Set([4400, 4401, 4403, 4404])
const TERMINAL_TICKET_HTTP_STATUSES = new Set([400, 401, 403, 404])
const MAX_RECONNECT_DELAY_MS = 15_000
const BASE_RECONNECT_DELAY_MS = 1_000

/**
 * Merges message lists chronologically (oldest-first by created_at, then id)
 * while deduplicating by message ID.
 */
export function mergeMessagesChronologically(
  existing: ChatMessage[],
  incoming: ChatMessage[]
): ChatMessage[] {
  const byId = new Map<string, ChatMessage>()
  for (const msg of existing) {
    byId.set(msg.id, msg)
  }
  for (const msg of incoming) {
    byId.set(msg.id, msg)
  }
  return Array.from(byId.values()).sort((a, b) => {
    const timeDiff = Date.parse(a.created_at) - Date.parse(b.created_at)
    if (timeDiff !== 0 && !Number.isNaN(timeDiff)) {
      return timeDiff
    }
    return a.id.localeCompare(b.id)
  })
}

function appendUniqueMessageToCache(
  queryClient: QueryClient,
  conversationId: string,
  message: ChatMessage
): void {
  queryClient.setQueryData<ConversationMessagesWindow>(
    CHAT_QUERY_KEYS.messages(conversationId),
    (prev) => {
      if (!prev) {
        return {
          messages: [message],
          earliestLoadedPage: 1,
          totalCount: 1,
          pageSize: 20,
        }
      }
      const alreadyExists = prev.messages.some((m) => m.id === message.id)
      const merged = mergeMessagesChronologically(prev.messages, [message])
      return {
        ...prev,
        messages: merged,
        totalCount: alreadyExists ? prev.totalCount : prev.totalCount + 1,
      }
    }
  )
}

function updateConversationPreviewInCache(
  queryClient: QueryClient,
  conversationId: string,
  message: ChatMessage
): void {
  const preview = message.body.replace(/\s+/g, ' ').trim().slice(0, 255)
  queryClient.setQueryData<ApiResponse<ConversationSummary>>(
    CHAT_QUERY_KEYS.conversation(conversationId),
    (prev) => {
      if (!prev?.data) {
        return prev
      }
      return {
        ...prev,
        data: {
          ...prev.data,
          last_message_at: message.created_at,
          last_message_preview: preview,
        },
      }
    }
  )
}

function updateMessageInCache(
  queryClient: QueryClient,
  conversationId: string,
  updatedMessage: ChatMessage,
  lastMessagePreview?: string
): void {
  queryClient.setQueryData<ConversationMessagesWindow>(
    CHAT_QUERY_KEYS.messages(conversationId),
    (prev) => {
      if (!prev) {
        return prev
      }
      let found = false
      const nextMessages = prev.messages.map((msg) => {
        if (msg.id === updatedMessage.id) {
          found = true
          return {
            ...msg,
            ...updatedMessage,
          }
        }
        return msg
      })
      if (!found) {
        return prev
      }
      return {
        ...prev,
        messages: nextMessages,
      }
    }
  )

  if (lastMessagePreview !== undefined) {
    queryClient.setQueryData<ApiResponse<ConversationSummary>>(
      CHAT_QUERY_KEYS.conversation(conversationId),
      (prev) => {
        if (!prev?.data) {
          return prev
        }
        return {
          ...prev,
          data: {
            ...prev.data,
            last_message_preview: lastMessagePreview,
          },
        }
      }
    )
  }
}

export function useConversations(
  params?: ConversationListParams,
  options?: { enabled?: boolean }
) {
  const { isAuthenticated } = useAuth()
  return useQuery({
    queryKey: CHAT_QUERY_KEYS.conversationsList(params),
    queryFn: () => chatService.getConversations(params),
    enabled: isAuthenticated && (options?.enabled ?? true),
    staleTime: 5_000,
    refetchInterval: 5_000,
    refetchIntervalInBackground: false,
  })
}

export function useConversationUnreadCount({
  propertyId,
  counterpartId,
  role,
  enabled = true,
}: {
  propertyId?: string
  counterpartId?: string
  role: ChatRole
  enabled?: boolean
}): number {
  const { data } = useConversations(
    { role, property_id: propertyId, page: 1, page_size: 50 },
    { enabled: Boolean(propertyId) && enabled }
  )

  const items = data?.results ?? []
  const matched =
    items.find((conv) => conv.counterpart.id === counterpartId) ??
    (role === 'participant' && !counterpartId ? items[0] : undefined)

  return matched?.unread_count ?? 0
}

export function useConversation(conversationId?: string) {
  const { isAuthenticated } = useAuth()
  return useQuery({
    queryKey: CHAT_QUERY_KEYS.conversation(conversationId ?? ''),
    queryFn: () => chatService.getConversation(conversationId!),
    enabled: isAuthenticated && Boolean(conversationId),
    staleTime: 10_000,
  })
}

/**
 * Loads the newest chronological page of messages immediately (since the backend
 * paginates oldest-first) and provides `loadOlderMessages` to prepend earlier pages
 * without duplicates.
 */
export function useConversationMessages(conversationId?: string, pageSize = 20) {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [isLoadingOlder, setIsLoadingOlder] = useState(false)
  const loadingOlderRef = useRef(false)

  const query = useQuery<ConversationMessagesWindow>({
    queryKey: CHAT_QUERY_KEYS.messages(conversationId ?? ''),
    queryFn: async () => {
      const id = conversationId!
      const firstPage = await chatService.getMessages(id, 1, pageSize)
      if (firstPage.count <= pageSize) {
        return {
          messages: mergeMessagesChronologically([], firstPage.results),
          earliestLoadedPage: 1,
          totalCount: firstPage.count,
          pageSize,
        }
      }

      const lastPage = Math.max(1, Math.ceil(firstPage.count / pageSize))
      const latestPageData = await chatService.getMessages(id, lastPage, pageSize)
      return {
        messages: mergeMessagesChronologically([], latestPageData.results),
        earliestLoadedPage: lastPage,
        totalCount: latestPageData.count,
        pageSize,
      }
    },
    enabled: isAuthenticated && Boolean(conversationId),
    staleTime: 10_000,
  })

  const earliestLoadedPage = query.data?.earliestLoadedPage ?? 1
  const hasOlderMessages = Boolean(conversationId) && earliestLoadedPage > 1

  const loadOlderMessages = useCallback(async () => {
    if (!conversationId || loadingOlderRef.current || earliestLoadedPage <= 1) {
      return
    }
    const targetPage = earliestLoadedPage - 1
    loadingOlderRef.current = true
    setIsLoadingOlder(true)
    try {
      const olderData = await chatService.getMessages(
        conversationId,
        targetPage,
        pageSize
      )
      queryClient.setQueryData<ConversationMessagesWindow>(
        CHAT_QUERY_KEYS.messages(conversationId),
        (prev) => {
          if (!prev) {
            return {
              messages: mergeMessagesChronologically([], olderData.results),
              earliestLoadedPage: targetPage,
              totalCount: olderData.count,
              pageSize,
            }
          }
          return {
            ...prev,
            messages: mergeMessagesChronologically(olderData.results, prev.messages),
            earliestLoadedPage: Math.min(prev.earliestLoadedPage, targetPage),
            totalCount: olderData.count,
          }
        }
      )
    } finally {
      loadingOlderRef.current = false
      setIsLoadingOlder(false)
    }
  }, [conversationId, earliestLoadedPage, pageSize, queryClient])

  return {
    ...query,
    messages: query.data?.messages ?? [],
    totalCount: query.data?.totalCount ?? 0,
    hasOlderMessages,
    isLoadingOlder,
    loadOlderMessages,
  }
}

export function useInitiateConversation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: CreateConversationPayload) =>
      chatService.createConversation(payload),
    onSuccess: (response) => {
      if (response.data) {
        queryClient.setQueryData(
          CHAT_QUERY_KEYS.conversation(response.data.id),
          response
        )
      }
      queryClient.invalidateQueries({ queryKey: CHAT_QUERY_KEYS.conversations() })
    },
  })
}

export function useSendMessage() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      conversationId,
      body,
    }: {
      conversationId: string
      body: string
    }) => chatService.sendMessage(conversationId, body),
    onSuccess: (response, variables) => {
      if (response.data) {
        appendUniqueMessageToCache(
          queryClient,
          variables.conversationId,
          response.data
        )
        updateConversationPreviewInCache(
          queryClient,
          variables.conversationId,
          response.data
        )
      }
      queryClient.invalidateQueries({ queryKey: CHAT_QUERY_KEYS.conversations() })
    },
  })
}

export function useEditMessage() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      conversationId,
      messageId,
      body,
    }: {
      conversationId: string
      messageId: string
      body: string
    }) => chatService.editMessage(conversationId, messageId, body),
    onSuccess: (response, variables) => {
      if (response.data) {
        updateMessageInCache(
          queryClient,
          variables.conversationId,
          response.data
        )
      }
      queryClient.invalidateQueries({
        queryKey: CHAT_QUERY_KEYS.conversation(variables.conversationId),
      })
      queryClient.invalidateQueries({ queryKey: CHAT_QUERY_KEYS.conversations() })
    },
  })
}

export function useDeleteMessage() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      conversationId,
      messageId,
    }: {
      conversationId: string
      messageId: string
    }) => chatService.deleteMessage(conversationId, messageId),
    onSuccess: (response, variables) => {
      if (response.data) {
        updateMessageInCache(
          queryClient,
          variables.conversationId,
          response.data
        )
      }
      queryClient.invalidateQueries({
        queryKey: CHAT_QUERY_KEYS.conversation(variables.conversationId),
      })
      queryClient.invalidateQueries({ queryKey: CHAT_QUERY_KEYS.conversations() })
    },
  })
}

export function useMarkConversationRead() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (conversationId: string) =>
      chatService.markConversationRead(conversationId),
    onSuccess: (response, conversationId) => {
      if (response.data) {
        queryClient.setQueryData(
          CHAT_QUERY_KEYS.conversation(conversationId),
          response
        )
      }
      queryClient.invalidateQueries({ queryKey: CHAT_QUERY_KEYS.conversations() })
    },
  })
}

export type ChatSocketStatus =
  | 'idle'
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'closed'
  | 'error'

export interface UseConversationSocketOptions {
  conversationId?: string
  enabled?: boolean
  onReadEvent?: (event: ChatReadEventData) => void
}

export function useConversationSocket({
  conversationId,
  enabled = true,
  onReadEvent,
}: UseConversationSocketOptions) {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()

  const [status, setStatus] = useState<ChatSocketStatus>('idle')
  const [lastError, setLastError] = useState<string | null>(null)
  const [lastReadEvent, setLastReadEvent] = useState<ChatReadEventData | null>(null)

  const onReadEventRef = useRef(onReadEvent)
  useEffect(() => {
    onReadEventRef.current = onReadEvent
  }, [onReadEvent])

  useEffect(() => {
    if (!isAuthenticated || !enabled || !conversationId) {
      return
    }

    let disposed = false
    let activeSocket: WebSocket | null = null
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null
    let retryAttempt = 0
    let hasConnectedOnce = false

    const clearTimer = () => {
      if (reconnectTimer !== null) {
        clearTimeout(reconnectTimer)
        reconnectTimer = null
      }
    }

    const cleanupSocket = (ws: WebSocket | null) => {
      if (!ws) {
        return
      }
      ws.onopen = null
      ws.onmessage = null
      ws.onerror = null
      ws.onclose = null
      if (
        ws.readyState === WebSocket.OPEN ||
        ws.readyState === WebSocket.CONNECTING
      ) {
        ws.close()
      }
    }

    const scheduleReconnect = () => {
      if (disposed) {
        return
      }
      const delay = Math.min(
        BASE_RECONNECT_DELAY_MS * 2 ** retryAttempt,
        MAX_RECONNECT_DELAY_MS
      )
      retryAttempt += 1
      setStatus('reconnecting')
      clearTimer()
      reconnectTimer = setTimeout(() => {
        if (!disposed) {
          void connect()
        }
      }, delay)
    }

    const connect = async () => {
      if (disposed) {
        return
      }

      let ticket: string
      try {
        const ticketRes = await chatService.createWebSocketTicket(conversationId)
        ticket = ticketRes.data?.ticket ?? ''
        if (!ticket) {
          throw new Error('Missing WebSocket authentication ticket.')
        }
      } catch (err: unknown) {
        if (!disposed) {
          if (
            axios.isAxiosError(err) &&
            err.response?.status !== undefined &&
            TERMINAL_TICKET_HTTP_STATUSES.has(err.response.status)
          ) {
            setStatus('error')
            setLastError('Unable to open live chat connection.')
            return
          }
          scheduleReconnect()
        }
        return
      }

      if (disposed) {
        return
      }

      const wsUrl = buildConversationWebSocketUrl(conversationId, ticket)
      const ws = new WebSocket(wsUrl)
      activeSocket = ws
      setStatus(hasConnectedOnce ? 'reconnecting' : 'connecting')

      ws.onopen = () => {
        if (disposed || activeSocket !== ws) {
          cleanupSocket(ws)
          return
        }
        const isReconnect = hasConnectedOnce
        hasConnectedOnce = true
        retryAttempt = 0
        setStatus('connected')
        setLastError(null)

        if (isReconnect) {
          queryClient.invalidateQueries({
            queryKey: CHAT_QUERY_KEYS.messages(conversationId),
          })
          queryClient.invalidateQueries({
            queryKey: CHAT_QUERY_KEYS.conversation(conversationId),
          })
          queryClient.invalidateQueries({
            queryKey: CHAT_QUERY_KEYS.conversations(),
          })
        }
      }

      ws.onmessage = (messageEvent) => {
        if (disposed || activeSocket !== ws) {
          return
        }
        let parsed: ChatWebSocketEvent
        try {
          parsed = JSON.parse(String(messageEvent.data)) as ChatWebSocketEvent
        } catch {
          return
        }

        if (parsed.type === 'chat.message') {
          if (parsed.data.conversation_id !== conversationId) {
            return
          }
          const incomingMessage: ChatMessage = {
            id: parsed.data.id,
            sender: parsed.data.sender,
            body: parsed.data.body,
            created_at: parsed.data.created_at,
            edited_at: parsed.data.edited_at ?? null,
            deleted_at: parsed.data.deleted_at ?? null,
            is_edited: Boolean(parsed.data.is_edited),
            is_deleted: Boolean(parsed.data.is_deleted),
          }
          appendUniqueMessageToCache(queryClient, conversationId, incomingMessage)
          updateConversationPreviewInCache(
            queryClient,
            conversationId,
            incomingMessage
          )
          queryClient.invalidateQueries({
            queryKey: CHAT_QUERY_KEYS.conversations(),
          })
          return
        }

        if (
          parsed.type === 'chat.message_updated' ||
          parsed.type === 'chat.message_deleted'
        ) {
          if (parsed.data.conversation_id !== conversationId) {
            return
          }
          const updatedMessage: ChatMessage = {
            id: parsed.data.id,
            sender: parsed.data.sender,
            body: parsed.data.body,
            created_at: parsed.data.created_at,
            edited_at: parsed.data.edited_at ?? null,
            deleted_at: parsed.data.deleted_at ?? null,
            is_edited: Boolean(parsed.data.is_edited),
            is_deleted: Boolean(parsed.data.is_deleted),
          }
          updateMessageInCache(
            queryClient,
            conversationId,
            updatedMessage,
            parsed.data.last_message_preview
          )
          queryClient.invalidateQueries({
            queryKey: CHAT_QUERY_KEYS.conversations(),
          })
          return
        }

        if (parsed.type === 'chat.read') {
          if (parsed.data.conversation_id !== conversationId) {
            return
          }
          setLastReadEvent(parsed.data)
          onReadEventRef.current?.(parsed.data)
          return
        }

        if (parsed.type === 'chat.error') {
          setLastError(parsed.error)
        }
      }

      ws.onerror = () => {
        if (disposed || activeSocket !== ws) {
          return
        }
        setStatus('error')
      }

      ws.onclose = (closeEvent) => {
        if (disposed || activeSocket !== ws) {
          return
        }
        activeSocket = null
        if (TERMINAL_WS_CLOSE_CODES.has(closeEvent.code)) {
          setStatus('closed')
          return
        }
        scheduleReconnect()
      }
    }

    void connect()

    return () => {
      disposed = true
      clearTimer()
      cleanupSocket(activeSocket)
      activeSocket = null
    }
  }, [conversationId, enabled, isAuthenticated, queryClient])

  return {
    status: !isAuthenticated || !enabled || !conversationId ? 'idle' : status,
    lastError,
    lastReadEvent:
      lastReadEvent?.conversation_id === conversationId ? lastReadEvent : null,
  }
}

