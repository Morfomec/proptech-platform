import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import {
  useConversation,
  useConversationMessages,
  useConversationSocket,
  useDeleteMessage,
  useEditMessage,
  useMarkConversationRead,
} from '../../hooks/useChat'
import { getMediaUrl } from '../../utils/imageUrl'
import { Alert, Avatar, Button, Spinner, useToast } from '../ui'
import { extractApiErrorMessage } from '../../utils/application'
import { MessageComposer } from './MessageComposer'

const MESSAGE_EDIT_DELETE_WINDOW_MS = 15 * 60 * 1000

function isWithinEditDeleteWindow(createdAt: string, nowMs: number): boolean {
  const createdMs = new Date(createdAt).getTime()
  if (Number.isNaN(createdMs)) return false
  return nowMs - createdMs <= MESSAGE_EDIT_DELETE_WINDOW_MS
}

export interface ChatThreadProps {
  conversationId: string
  onBack?: () => void
  compactHeader?: boolean
  onClose?: () => void
  socketEnabled?: boolean
}

function formatMessageTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

function formatMessageDay(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const now = new Date()
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()
  if (sameDay) return 'Today'
  return date.toLocaleDateString([], {
    day: 'numeric',
    month: 'short',
    year: date.getFullYear() !== now.getFullYear() ? 'numeric' : undefined,
  })
}

const DISRUPTED_SOCKET_META: Record<string, { label: string; dotClass: string }> = {
  reconnecting: { label: 'Reconnecting…', dotClass: 'bg-[#F59E0B]' },
  error: { label: 'Connection lost', dotClass: 'bg-[#DC2626]' },
  closed: { label: 'Disconnected', dotClass: 'bg-[#9CA3AF]' },
}

export const ChatThread: React.FC<ChatThreadProps> = ({
  conversationId,
  onBack,
  compactHeader = false,
  onClose,
  socketEnabled = true,
}) => {
  const { user } = useAuth()
  const scrollContainerRef = useRef<HTMLDivElement>(null)
  const isNearBottomRef = useRef(true)
  const initialScrolledConvRef = useRef<string | null>(null)
  const prevLastMessageIdRef = useRef<string | null>(null)
  const prependScrollStateRef = useRef<{
    active: boolean
    prevScrollHeight: number
    prevScrollTop: number
  }>({ active: false, prevScrollHeight: 0, prevScrollTop: 0 })
  const lastMarkedKeyRef = useRef<string | null>(null)

  const {
    data: conversationRes,
    isLoading: isConversationLoading,
    isError: isConversationError,
    refetch: refetchConversation,
  } = useConversation(conversationId)

  const {
    messages,
    hasOlderMessages,
    isLoadingOlder,
    loadOlderMessages,
    isLoading: isMessagesLoading,
    isError: isMessagesError,
    refetch: refetchMessages,
  } = useConversationMessages(conversationId)

  const markRead = useMarkConversationRead()
  const { mutate: markReadMutate, isPending: isMarkReadPending } = markRead

  const { toast } = useToast()
  const editMessageMutation = useEditMessage()
  const deleteMessageMutation = useDeleteMessage()

  const [nowMs, setNowMs] = useState(() => Date.now())
  const [editingMessageId, setEditingMessageId] = useState<string | null>(null)
  const [editingBody, setEditingBody] = useState('')
  const [editError, setEditError] = useState<string | null>(null)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)

  useEffect(() => {
    const interval = window.setInterval(() => {
      setNowMs(Date.now())
    }, 30_000)
    return () => window.clearInterval(interval)
  }, [])

  const handleStartEdit = (messageId: string, currentBody: string) => {
    setConfirmDeleteId(null)
    setEditError(null)
    setEditingMessageId(messageId)
    setEditingBody(currentBody)
  }

  const handleCancelEdit = () => {
    setEditingMessageId(null)
    setEditingBody('')
    setEditError(null)
  }

  const handleSaveEdit = async (messageId: string) => {
    const trimmed = editingBody.trim()
    if (!trimmed) {
      setEditError('Message cannot be empty.')
      return
    }
    if (editingBody.length > 4000) {
      setEditError('Message cannot exceed 4,000 characters.')
      return
    }
    setEditError(null)
    try {
      await editMessageMutation.mutateAsync({
        conversationId,
        messageId,
        body: editingBody,
      })
      setEditingMessageId(null)
      setEditingBody('')
    } catch (err) {
      setEditError(
        extractApiErrorMessage(err, 'Failed to update message. Please try again.')
      )
    }
  }

  const handleConfirmDelete = async (messageId: string) => {
    try {
      await deleteMessageMutation.mutateAsync({
        conversationId,
        messageId,
      })
      setConfirmDeleteId(null)
      if (editingMessageId === messageId) {
        setEditingMessageId(null)
        setEditingBody('')
      }
    } catch (err) {
      setConfirmDeleteId(null)
      toast.error(
        extractApiErrorMessage(err, 'Failed to delete message. Please try again.')
      )
    }
  }

  const { status: socketStatus, lastReadEvent } = useConversationSocket({
    conversationId,
    enabled: Boolean(conversationId) && socketEnabled,
  })

  const conversation = conversationRes?.data

  // Authoritative REST mark-as-read when active conversation is visible and has unread messages
  useEffect(() => {
    if (!socketEnabled || !conversation || conversation.id !== conversationId) {
      return
    }
    if (conversation.unread_count <= 0 || isMarkReadPending) {
      return
    }
    const readKey = `${conversation.id}:${conversation.last_message_at ?? 'none'}:${conversation.unread_count}`
    if (lastMarkedKeyRef.current === readKey) {
      return
    }
    lastMarkedKeyRef.current = readKey
    markReadMutate(conversation.id)
  }, [conversation, conversationId, isMarkReadPending, markReadMutate, socketEnabled])

  const scrollToBottom = useCallback(() => {
    const el = scrollContainerRef.current
    if (!el) return
    el.scrollTop = el.scrollHeight
    isNearBottomRef.current = true
  }, [])

  const handleScroll = () => {
    const el = scrollContainerRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    isNearBottomRef.current = distanceFromBottom < 80
  }

  const handleLoadOlder = async () => {
    const el = scrollContainerRef.current
    if (el) {
      prependScrollStateRef.current = {
        active: true,
        prevScrollHeight: el.scrollHeight,
        prevScrollTop: el.scrollTop,
      }
    }
    try {
      await loadOlderMessages()
    } catch {
      prependScrollStateRef.current.active = false
    }
  }

  // Reset tracking when conversation changes
  useEffect(() => {
    initialScrolledConvRef.current = null
    prevLastMessageIdRef.current = null
    isNearBottomRef.current = true
    prependScrollStateRef.current.active = false
  }, [conversationId])

  // Preserve scroll position on prepend, or auto-scroll on initial load / new bottom message
  useLayoutEffect(() => {
    const el = scrollContainerRef.current
    if (!el) return

    if (prependScrollStateRef.current.active) {
      const { prevScrollHeight, prevScrollTop } = prependScrollStateRef.current
      el.scrollTop = el.scrollHeight - prevScrollHeight + prevScrollTop
      prependScrollStateRef.current.active = false
      return
    }

    if (messages.length === 0) {
      return
    }

    const lastMessage = messages[messages.length - 1]
    const isInitialLoad = initialScrolledConvRef.current !== conversationId
    const hasNewBottomMessage =
      prevLastMessageIdRef.current !== null &&
      prevLastMessageIdRef.current !== lastMessage.id

    if (isInitialLoad) {
      el.scrollTop = el.scrollHeight
      isNearBottomRef.current = true
      initialScrolledConvRef.current = conversationId
    } else if (
      hasNewBottomMessage &&
      (isNearBottomRef.current || lastMessage.sender.id === user?.id)
    ) {
      el.scrollTop = el.scrollHeight
      isNearBottomRef.current = true
    }

    prevLastMessageIdRef.current = lastMessage.id
  }, [conversationId, messages, user?.id])

  // Determine the latest own message seen by counterpart (UI-only from chat.read)
  const currentUserId = user?.id
  const latestSeenOwnMessageId = useMemo(() => {
    if (!lastReadEvent || !currentUserId || lastReadEvent.reader.id === currentUserId) {
      return null
    }
    const readAtMs = Date.parse(lastReadEvent.last_read_at)
    if (Number.isNaN(readAtMs)) return null

    let seenId: string | null = null
    for (const msg of messages) {
      if (msg.sender.id !== currentUserId) continue
      const msgMs = Date.parse(msg.created_at)
      if (!Number.isNaN(msgMs) && msgMs <= readAtMs) {
        seenId = msg.id
      }
    }
    return seenId
  }, [lastReadEvent, messages, currentUserId])

  if (isConversationLoading) {
    return (
      <div className="flex h-full items-center justify-center bg-[#F9FAFB]">
        <Spinner size="md" />
      </div>
    )
  }

  if (isConversationError || !conversation) {
    return (
      <div className="flex h-full flex-col items-center justify-center bg-[#F9FAFB] p-6 text-center">
        <Alert variant="error" className="max-w-md">
          Unable to load this conversation.
        </Alert>
        <div className="mt-4 flex items-center gap-2">
          {onBack && (
            <Button type="button" variant="outline" size="sm" onClick={onBack}>
              Back to messages
            </Button>
          )}
          <Button
            type="button"
            variant="primary"
            size="sm"
            onClick={() => void refetchConversation()}
          >
            Retry
          </Button>
        </div>
      </div>
    )
  }

  const propertyThumb = getMediaUrl(conversation.property.primary_image_url)
  const counterpartAvatar = getMediaUrl(conversation.counterpart.profile_image)
  const disruptedStatusMeta = DISRUPTED_SOCKET_META[socketStatus]
  const propertyDetailUrl =
    conversation.role === 'owner'
      ? `/app/owner/properties/${conversation.property.id}`
      : user?.is_tenant
        ? `/app/tenant/properties/${conversation.property.id}`
        : `/properties/${conversation.property.id}`
  const counterpartRoleLabel =
    conversation.role === 'owner' ? 'Interested Tenant' : 'Property Owner'

  return (
    <div className="flex h-full flex-col bg-[#F9FAFB]">
      {/* Thread Header */}
      <header className="flex items-center justify-between gap-3 border-b border-[#D1D5DB] bg-white px-4 py-3">
        {/* Left: Back button (mobile) + Counterpart Identity */}
        <div className="flex min-w-0 items-center gap-3">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              aria-label="Back to conversations"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#E5E7EB] text-[#4B5563] hover:bg-gray-50 md:hidden"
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
              >
                <path d="m15 18-6-6 6-6" />
              </svg>
            </button>
          )}

          <Avatar
            src={counterpartAvatar || undefined}
            name={conversation.counterpart.full_name}
            size="md"
            className="shrink-0"
          />

          <div className="min-w-0">
            <h2 className="truncate text-sm font-medium text-[#111827]">
              {conversation.counterpart.full_name}
            </h2>
            <p className="truncate text-xs text-[#6B7280]">
              {compactHeader
                ? `${counterpartRoleLabel} · ${conversation.property.title}`
                : counterpartRoleLabel}
            </p>
          </div>
        </div>

        {/* Right: Disrupted-connection notice + Property Context (full) or Close button (compact) */}
        <div className="flex min-w-0 items-center gap-2">
          {disruptedStatusMeta && (
            <div className="hidden sm:inline-flex shrink-0 items-center gap-1.5 rounded-full border border-[#E5E7EB] bg-[#F9FAFB] px-2.5 py-1 text-[11px] text-[#4B5563]">
              <span className={`h-1.5 w-1.5 rounded-full ${disruptedStatusMeta.dotClass}`} />
              <span>{disruptedStatusMeta.label}</span>
            </div>
          )}

          {compactHeader ? (
            onClose && (
              <button
                type="button"
                onClick={onClose}
                aria-label="Close chat panel"
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#E5E7EB] text-[#4B5563] hover:bg-gray-50 hover:text-[#111827]"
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
                >
                  <path d="M18 6 6 18" />
                  <path d="m6 6 12 12" />
                </svg>
              </button>
            )
          ) : (
            <Link
              to={propertyDetailUrl}
              className="group flex min-w-0 max-w-[190px] sm:max-w-[280px] items-center gap-2.5 rounded-lg border border-[#E5E7EB] bg-[#F9FAFB] px-2.5 py-1.5 transition-colors hover:border-[#408A71]/40 hover:bg-[#F4F8F6]"
              title={`View ${conversation.property.title}`}
            >
              {propertyThumb ? (
                <img
                  src={propertyThumb}
                  alt={conversation.property.title}
                  className="h-9 w-11 shrink-0 rounded-md object-cover border border-[#E5E7EB]"
                />
              ) : (
                <div className="flex h-9 w-11 shrink-0 items-center justify-center rounded-md border border-[#E5E7EB] bg-white text-[#9CA3AF]">
                  <svg
                    xmlns="http://www.w3.org/2000/svg"
                    width="16"
                    height="16"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" />
                  </svg>
                </div>
              )}

              <div className="min-w-0 flex-1 text-left">
                <p className="truncate text-xs font-medium text-[#111827] group-hover:text-[#408A71] transition-colors">
                  {conversation.property.title}
                </p>
                <p className="truncate text-[11px] text-[#6B7280]">
                  {conversation.property.locality}, {conversation.property.city}
                </p>
              </div>

              <svg
                xmlns="http://www.w3.org/2000/svg"
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
                className="hidden sm:block shrink-0 text-[#9CA3AF] group-hover:text-[#408A71] transition-colors"
              >
                <path d="m9 18 6-6-6-6" />
              </svg>
            </Link>
          )}
        </div>
      </header>

      {/* Scrollable Messages */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-4 py-3.5 space-y-1.5"
      >
        {hasOlderMessages && (
          <div className="flex justify-center pb-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              isLoading={isLoadingOlder}
              onClick={() => void handleLoadOlder()}
            >
              Load older messages
            </Button>
          </div>
        )}

        {isMessagesLoading && (
          <div className="flex justify-center py-8">
            <Spinner size="md" />
          </div>
        )}

        {!isMessagesLoading && isMessagesError && (
          <div className="py-8 text-center">
            <p className="text-sm text-[#4B5563]">Failed to load messages.</p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void refetchMessages()}
              className="mt-3"
            >
              Retry
            </Button>
          </div>
        )}

        {!isMessagesLoading && !isMessagesError && messages.length === 0 && (
          <div className="flex h-full min-h-[200px] items-center justify-center text-center">
            <div>
              <p className="text-sm font-medium text-[#111827]">
                No messages yet
              </p>
              <p className="mt-1 text-xs text-[#6B7280]">
                Send a message below to start the conversation.
              </p>
            </div>
          </div>
        )}

        {!isMessagesLoading &&
          !isMessagesError &&
          messages.map((msg, index) => {
            const isOwn = msg.sender.id === user?.id
            const canModify =
              isOwn &&
              !msg.is_deleted &&
              isWithinEditDeleteWindow(msg.created_at, nowMs)
            const currentDay = formatMessageDay(msg.created_at)
            const prevDay =
              index > 0 ? formatMessageDay(messages[index - 1].created_at) : ''
            const showDayDivider = currentDay && currentDay !== prevDay

            return (
              <React.Fragment key={msg.id}>
                {showDayDivider && (
                  <div className="flex justify-center py-1">
                    <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] text-[#6B7280] border border-[#E5E7EB]">
                      {currentDay}
                    </span>
                  </div>
                )}

                <div
                  className={`group flex flex-col ${
                    isOwn ? 'items-end' : 'items-start'
                  }`}
                >
                  <div
                    className={`flex items-center gap-1.5 ${
                      isOwn ? 'flex-row' : 'flex-row-reverse'
                    } max-w-[85%] sm:max-w-[74%]`}
                  >
                    {canModify && editingMessageId !== msg.id && (
                      <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                        <button
                          type="button"
                          onClick={() => handleStartEdit(msg.id, msg.body)}
                          title="Edit message"
                          aria-label="Edit message"
                          className="rounded-md p-1 text-[#6B7280] hover:bg-[#F3F4F6] hover:text-[#111827] transition-colors"
                        >
                          <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}>
                            <path strokeLinecap="round" strokeLinejoin="round" d="M16.862 4.487l1.687-1.688a1.875 1.875 0 112.652 2.652L10.582 16.07a4.5 4.5 0 01-1.897 1.13L6 18l.8-2.685a4.5 4.5 0 011.13-1.897l8.932-8.931z" />
                          </svg>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingMessageId(null)
                            setConfirmDeleteId(
                              confirmDeleteId === msg.id ? null : msg.id
                            )
                          }}
                          title="Delete message"
                          aria-label="Delete message"
                          className="rounded-md p-1 text-[#6B7280] hover:bg-[#FEF2F2] hover:text-[#DC2626] transition-colors"
                        >
                          <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}>
                            <path strokeLinecap="round" strokeLinejoin="round" d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0" />
                          </svg>
                        </button>
                      </div>
                    )}

                    <div
                      className={`rounded-2xl px-3.5 py-2 text-[13.5px] leading-snug break-words whitespace-pre-wrap ${
                        msg.is_deleted
                          ? 'bg-[#F9FAFB] text-[#6B7280] border border-dashed border-[#D1D5DB]'
                          : isOwn
                            ? 'rounded-br-sm bg-[#ECF5F2] text-[#111827] border border-[#C6DFD5]'
                            : 'rounded-bl-sm bg-white text-[#111827] border border-[#D1D5DB]'
                      }`}
                    >
                      {msg.is_deleted ? (
                        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5">
                          <span className="inline-flex items-center gap-1.5 italic text-[13px] text-[#6B7280]">
                            <svg className="h-3.5 w-3.5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75}>
                              <circle cx="12" cy="12" r="9" />
                              <path strokeLinecap="round" d="M5.636 5.636l12.728 12.728" />
                            </svg>
                            This message was deleted
                          </span>
                          <span className="shrink-0 text-[10px] leading-none text-[#9CA3AF] tabular-nums">
                            {formatMessageTime(msg.created_at)}
                          </span>
                        </div>
                      ) : editingMessageId === msg.id ? (
                        <div className="min-w-[210px] sm:min-w-[260px] space-y-2">
                          <textarea
                            value={editingBody}
                            onChange={(e) => setEditingBody(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter' && !e.shiftKey) {
                                e.preventDefault()
                                void handleSaveEdit(msg.id)
                              } else if (e.key === 'Escape') {
                                e.preventDefault()
                                handleCancelEdit()
                              }
                            }}
                            rows={2}
                            maxLength={4000}
                            autoFocus
                            className="w-full resize-none rounded-lg border border-[#3E7E67] bg-white px-2.5 py-1.5 text-[13px] text-[#111827] focus:outline-none"
                          />
                          {editError && (
                            <p className="text-[11px] text-[#DC2626]">{editError}</p>
                          )}
                          <div className="flex items-center justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={handleCancelEdit}
                              disabled={editMessageMutation.isPending}
                              className="rounded-md border border-[#D1D5DB] bg-white px-2.5 py-1 text-[11px] font-medium text-[#374151] hover:bg-[#F9FAFB]"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleSaveEdit(msg.id)}
                              disabled={editMessageMutation.isPending || !editingBody.trim()}
                              className="rounded-md bg-[#3E7E67] px-2.5 py-1 text-[11px] font-medium text-white hover:bg-[#2F6451] disabled:opacity-50"
                            >
                              {editMessageMutation.isPending ? 'Saving…' : 'Save'}
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div className="flex flex-wrap items-end justify-end gap-x-2.5 gap-y-0.5">
                          <span className="min-w-0 flex-1 text-left">{msg.body}</span>
                          <span className="shrink-0 inline-flex items-center gap-1 text-[10px] leading-none text-[#6B7280] tabular-nums pb-0.5">
                            {msg.is_edited && (
                              <span className="italic text-[#6B7280]">Edited</span>
                            )}
                            <span>{formatMessageTime(msg.created_at)}</span>
                          </span>
                        </div>
                      )}
                    </div>
                  </div>

                  {isOwn && confirmDeleteId === msg.id && !msg.is_deleted && (
                    <div className="mt-1 flex items-center gap-2 rounded-lg border border-[#FCA5A5] bg-[#FEF2F2] px-2.5 py-1 text-[11px]">
                      <span className="text-[#991B1B]">Delete for everyone?</span>
                      <button
                        type="button"
                        onClick={() => void handleConfirmDelete(msg.id)}
                        disabled={deleteMessageMutation.isPending}
                        className="font-medium text-[#DC2626] hover:underline disabled:opacity-50"
                      >
                        {deleteMessageMutation.isPending ? 'Deleting…' : 'Delete'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        disabled={deleteMessageMutation.isPending}
                        className="text-[#6B7280] hover:text-[#111827]"
                      >
                        Cancel
                      </button>
                    </div>
                  )}

                  {isOwn && latestSeenOwnMessageId === msg.id && (
                    <span className="mt-1 text-[11px] text-[#6B7280]">Seen</span>
                  )}
                </div>
              </React.Fragment>
            )
          })}
      </div>

      {/* Composer */}
      <MessageComposer conversationId={conversationId} onSent={scrollToBottom} />
    </div>
  )
}

export default ChatThread
