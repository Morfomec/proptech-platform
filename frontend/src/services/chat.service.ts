import apiClient from '../api/client'
import { envConfig } from '../config/env'
import type { ApiResponse, PaginatedResponse } from '../types/api'
import type {
  ChatMessage,
  ConversationListParams,
  ConversationSummary,
  CreateConversationPayload,
  WebSocketTicketResponse,
} from '../types/chat'

/**
 * Derives the WebSocket origin from envConfig.apiBaseUrl by stripping any
 * trailing `/api/v1` path segment and switching http/https to ws/wss.
 */
export function getChatWebSocketOrigin(): string {
  const apiUrl = new URL(envConfig.apiBaseUrl)
  const wsProtocol = apiUrl.protocol === 'https:' ? 'wss:' : 'ws:'
  const basePath = apiUrl.pathname.replace(/\/api\/v1\/?$/, '').replace(/\/+$/, '')
  return `${wsProtocol}//${apiUrl.host}${basePath}`
}

/**
 * Builds an authenticated WebSocket URL using a backend-issued single-use ticket.
 * Never includes JWT access or refresh tokens in the URL.
 */
export function buildConversationWebSocketUrl(
  conversationId: string,
  ticket: string
): string {
  const origin = getChatWebSocketOrigin()
  return `${origin}/ws/chat/${encodeURIComponent(conversationId)}/?ticket=${encodeURIComponent(ticket)}`
}

export const chatService = {
  /**
   * Lists conversations for the authenticated user.
   * Connects to GET /api/v1/chat/conversations/.
   */
  async getConversations(
    params?: ConversationListParams
  ): Promise<PaginatedResponse<ConversationSummary>> {
    const response = await apiClient.get<PaginatedResponse<ConversationSummary>>(
      '/chat/conversations/',
      { params }
    )
    return response.data
  },

  /**
   * Retrieves a single conversation summary.
   * Connects to GET /api/v1/chat/conversations/{id}/.
   */
  async getConversation(id: string): Promise<ApiResponse<ConversationSummary>> {
    const response = await apiClient.get<ApiResponse<ConversationSummary>>(
      `/chat/conversations/${id}/`
    )
    return response.data
  },

  /**
   * Fetches paginated chronological (oldest-first) messages for a conversation.
   * Connects to GET /api/v1/chat/conversations/{id}/messages/.
   */
  async getMessages(
    id: string,
    page = 1,
    pageSize = 20
  ): Promise<PaginatedResponse<ChatMessage>> {
    const response = await apiClient.get<PaginatedResponse<ChatMessage>>(
      `/chat/conversations/${id}/messages/`,
      {
        params: {
          page,
          page_size: pageSize,
        },
      }
    )
    return response.data
  },

  /**
   * Creates or reuses a conversation.
   * Connects to POST /api/v1/chat/conversations/.
   */
  async createConversation(
    payload: CreateConversationPayload
  ): Promise<ApiResponse<ConversationSummary>> {
    const response = await apiClient.post<ApiResponse<ConversationSummary>>(
      '/chat/conversations/',
      payload
    )
    return response.data
  },

  /**
   * Sends a message in a conversation.
   * Connects to POST /api/v1/chat/conversations/{id}/messages/.
   */
  async sendMessage(id: string, body: string): Promise<ApiResponse<ChatMessage>> {
    const response = await apiClient.post<ApiResponse<ChatMessage>>(
      `/chat/conversations/${id}/messages/`,
      { body }
    )
    return response.data
  },

  /**
   * Edits a message sent by the authenticated user.
   * Connects to PATCH /api/v1/chat/conversations/{id}/messages/{messageId}/.
   */
  async editMessage(
    conversationId: string,
    messageId: string,
    body: string
  ): Promise<ApiResponse<ChatMessage>> {
    const response = await apiClient.patch<ApiResponse<ChatMessage>>(
      `/chat/conversations/${conversationId}/messages/${messageId}/`,
      { body }
    )
    return response.data
  },

  /**
   * Soft-deletes a message for both conversation participants.
   * Connects to DELETE /api/v1/chat/conversations/{id}/messages/{messageId}/.
   */
  async deleteMessage(
    conversationId: string,
    messageId: string
  ): Promise<ApiResponse<ChatMessage>> {
    const response = await apiClient.delete<ApiResponse<ChatMessage>>(
      `/chat/conversations/${conversationId}/messages/${messageId}/`
    )
    return response.data
  },

  /**
   * Authoritatively marks a conversation as read for the authenticated user.
   * Connects to POST /api/v1/chat/conversations/{id}/read/.
   */
  async markConversationRead(id: string): Promise<ApiResponse<ConversationSummary>> {
    const response = await apiClient.post<ApiResponse<ConversationSummary>>(
      `/chat/conversations/${id}/read/`
    )
    return response.data
  },

  /**
   * Issues a short-lived (30s) single-use opaque WebSocket ticket.
   * Connects to POST /api/v1/chat/ws-ticket/.
   */
  async createWebSocketTicket(
    conversationId?: string | null
  ): Promise<ApiResponse<WebSocketTicketResponse>> {
    const response = await apiClient.post<ApiResponse<WebSocketTicketResponse>>(
      '/chat/ws-ticket/',
      conversationId ? { conversation_id: conversationId } : {}
    )
    return response.data
  },
}

export default chatService

