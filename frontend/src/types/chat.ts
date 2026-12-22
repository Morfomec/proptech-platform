/**
 * Chat Types
 * Strictly aligned with backend apps.chat serializers and WebSocket event payloads.
 */

export type ChatRole = 'owner' | 'participant'

export interface ConversationPropertySummary {
  id: string
  title: string
  locality: string
  city: string
  primary_image_url: string | null
}

export interface ConversationCounterpart {
  id: string
  full_name: string
  profile_image: string | null
}

export interface ConversationSummary {
  id: string
  role: ChatRole
  property: ConversationPropertySummary
  counterpart: ConversationCounterpart
  last_message_at: string | null
  last_message_preview: string
  unread_count: number
  created_at: string
}

export interface ChatMessage {
  id: string
  sender: ConversationCounterpart
  body: string
  created_at: string
  edited_at?: string | null
  deleted_at?: string | null
  is_edited?: boolean
  is_deleted?: boolean
}

export interface CreateConversationPayload {
  property_id: string
  participant_id?: string | null
}

export interface ConversationListParams {
  role?: ChatRole
  property_id?: string
  page?: number
  page_size?: number
}

export interface WebSocketTicketResponse {
  ticket: string
  expires_in: number
}

export interface ChatMessageEventData {
  id: string
  conversation_id: string
  sender: ConversationCounterpart
  body: string
  created_at: string
  edited_at?: string | null
  deleted_at?: string | null
  is_edited?: boolean
  is_deleted?: boolean
  last_message_preview?: string
}

export interface ChatMessageEvent {
  type: 'chat.message'
  data: ChatMessageEventData
}

export interface ChatMessageUpdatedEvent {
  type: 'chat.message_updated'
  data: ChatMessageEventData
}

export interface ChatMessageDeletedEvent {
  type: 'chat.message_deleted'
  data: ChatMessageEventData
}

export interface ChatReadEventReader {
  id: string
  role: ChatRole
}

export interface ChatReadEventData {
  conversation_id: string
  reader: ChatReadEventReader
  last_read_at: string
}

export interface ChatReadEvent {
  type: 'chat.read'
  data: ChatReadEventData
}

export interface ChatErrorEvent {
  type: 'chat.error'
  error: string
}

export type ChatWebSocketEvent =
  | ChatMessageEvent
  | ChatMessageUpdatedEvent
  | ChatMessageDeletedEvent
  | ChatReadEvent
  | ChatErrorEvent

