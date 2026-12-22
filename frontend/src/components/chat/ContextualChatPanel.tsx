import React, { useMemo, useRef, useState } from 'react'
import {
  useConversations,
  useInitiateConversation,
  useSendMessage,
} from '../../hooks/useChat'
import type { ChatRole } from '../../types/chat'
import { Avatar, Button, Spinner, useToast } from '../ui'
import { ChatThread } from './ChatThread'

export interface ContextualChatPanelProps {
  propertyId: string
  propertyTitle?: string
  counterpartId: string
  counterpartName: string
  role: ChatRole
  isOpen: boolean
  onToggle: () => void
  mode?: 'panel' | 'drawer' | 'responsive' | 'embedded'
}

const MAX_MESSAGE_LENGTH = 4000

export const ContextualChatPanel: React.FC<ContextualChatPanelProps> = ({
  propertyId,
  propertyTitle,
  counterpartId,
  counterpartName,
  role,
  isOpen,
  onToggle,
  mode = 'panel',
}) => {
  const { toast } = useToast()
  const [createdConversationId, setCreatedConversationId] = useState<string | null>(
    null
  )
  const createdConvIdRef = useRef<string | null>(null)
  const [draftBody, setDraftBody] = useState('')
  const submittingRef = useRef(false)

  const {
    data: conversationsData,
    isLoading: isConversationsLoading,
    isError: isConversationsError,
    refetch: refetchConversations,
  } = useConversations(
    { role, property_id: propertyId, page: 1, page_size: 50 },
    { enabled: Boolean(propertyId) }
  )

  const initiateConversation = useInitiateConversation()
  const sendMessage = useSendMessage()

  const matchedConversation = useMemo(() => {
    const items = conversationsData?.results ?? []
    const exactMatch = items.find((conv) => conv.counterpart.id === counterpartId)
    if (exactMatch) return exactMatch
    if (role === 'participant' && !counterpartId) {
      return items[0] ?? null
    }
    return null
  }, [conversationsData?.results, counterpartId, role])

  const resolvedConversationId =
    matchedConversation?.id ?? createdConversationId ?? null

  const isSubmitting = initiateConversation.isPending || sendMessage.isPending
  const trimmedLength = draftBody.trim().length
  const isTooLong = draftBody.length > MAX_MESSAGE_LENGTH
  const canSendFirst =
    Boolean(propertyId) &&
    Boolean(counterpartId) &&
    !isConversationsLoading &&
    !isSubmitting &&
    trimmedLength > 0 &&
    !isTooLong

  const counterpartRoleLabel =
    role === 'owner' ? 'Interested Tenant' : 'Property Owner'

  const handleFirstMessageSubmit = async () => {
    if (!canSendFirst || submittingRef.current) {
      return
    }
    submittingRef.current = true
    try {
      let targetConversationId =
        resolvedConversationId ?? createdConvIdRef.current
      if (!targetConversationId) {
        const initPayload =
          role === 'owner'
            ? { property_id: propertyId, participant_id: counterpartId }
            : { property_id: propertyId }
        const convRes = await initiateConversation.mutateAsync(initPayload)
        targetConversationId = convRes.data?.id ?? null
        if (!targetConversationId) {
          throw new Error('Conversation could not be created.')
        }
        createdConvIdRef.current = targetConversationId
      }

      await sendMessage.mutateAsync({
        conversationId: targetConversationId,
        body: draftBody,
      })
      setCreatedConversationId(targetConversationId)
      setDraftBody('')
    } catch {
      toast.error('Unable to send message right now. Please try again.')
    } finally {
      submittingRef.current = false
    }
  }

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault()
      void handleFirstMessageSubmit()
    }
  }

  const containerClassName = !isOpen
    ? 'hidden'
    : mode === 'drawer'
      ? 'fixed inset-0 z-50 flex flex-col bg-white'
      : mode === 'embedded'
        ? 'flex h-[480px] w-full flex-col overflow-hidden rounded-xl border border-[#D1D5DB] bg-white'
        : mode === 'responsive'
          ? 'fixed inset-0 z-50 flex h-[100dvh] w-full flex-col overflow-hidden bg-white lg:static lg:z-auto lg:h-[min(560px,calc(100vh-13rem))] lg:min-h-[400px] lg:w-[360px] xl:w-[380px] lg:rounded-xl lg:border lg:border-[#D1D5DB] lg:sticky lg:top-24'
          : 'flex h-[min(560px,calc(100vh-13rem))] min-h-[400px] w-full flex-col overflow-hidden rounded-xl border border-[#D1D5DB] bg-white lg:w-[360px] xl:w-[380px] lg:sticky lg:top-24'

  return (
    <aside
      aria-label={`Conversation with ${counterpartName}`}
      className={containerClassName}
    >
      {resolvedConversationId ? (
        <ChatThread
          conversationId={resolvedConversationId}
          compactHeader
          onClose={onToggle}
          socketEnabled={isOpen}
        />
      ) : (
        <div className="flex h-full flex-col bg-[#F9FAFB]">
          {/* Pre-conversation Header */}
          <header className="flex items-center justify-between gap-3 border-b border-[#D1D5DB] bg-white px-4 py-3">
            <div className="flex min-w-0 items-center gap-3">
              <Avatar name={counterpartName} size="md" className="shrink-0" />
              <div className="min-w-0">
                <h2 className="truncate text-sm font-medium text-[#111827]">
                  {counterpartName}
                </h2>
                <p className="truncate text-xs text-[#6B7280]">
                  {propertyTitle
                    ? `${counterpartRoleLabel} · ${propertyTitle}`
                    : counterpartRoleLabel}
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={onToggle}
              aria-label="Close chat panel"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#D1D5DB] text-[#4B5563] hover:bg-gray-50 hover:text-[#111827]"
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
          </header>

          {/* Body: Loading / Error / Empty */}
          <div className="flex flex-1 items-center justify-center p-6 text-center">
            {isConversationsLoading ? (
              <Spinner size="md" />
            ) : isConversationsError ? (
              <div>
                <p className="text-sm font-medium text-[#111827]">
                  Unable to load conversation
                </p>
                <p className="mt-1 text-xs text-[#6B7280]">
                  You can retry loading history or send a message below.
                </p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void refetchConversations()}
                  className="mt-3"
                >
                  Retry
                </Button>
              </div>
            ) : (
              <div className="max-w-xs">
                <p className="text-sm font-medium text-[#111827]">
                  Start a conversation
                </p>
                <p className="mt-1 text-xs text-[#6B7280]">
                  No messages yet with {counterpartName}. Send a message below to
                  discuss terms or ask questions.
                </p>
              </div>
            )}
          </div>

          {/* First-message Lazy Composer */}
          <div className="border-t border-[#D1D5DB] bg-white px-3.5 py-2.5">
            <div className="flex items-end gap-2">
              <textarea
                value={draftBody}
                onChange={(e) => setDraftBody(e.target.value)}
                onKeyDown={handleKeyDown}
                rows={1}
                maxLength={MAX_MESSAGE_LENGTH}
                disabled={isSubmitting || isConversationsLoading}
                placeholder="Write a message..."
                aria-label="Message input"
                className="min-h-[42px] max-h-28 flex-1 min-w-0 resize-none rounded-xl border border-[#D1D5DB] bg-white px-3.5 py-2.5 text-sm text-[#111827] placeholder:text-[#9CA3AF] focus:border-[#408A71] focus:outline-hidden focus:ring-2 focus:ring-[#408A71]/15 disabled:bg-gray-50 disabled:text-[#9CA3AF]"
              />

              <Button
                type="button"
                variant="primary"
                size="md"
                disabled={!canSendFirst}
                isLoading={isSubmitting}
                onClick={() => void handleFirstMessageSubmit()}
                className="h-[42px] shrink-0 rounded-xl px-4 font-semibold"
              >
                Send
              </Button>
            </div>

            <div className="mt-1.5 flex items-center justify-between text-[11px] text-[#6B7280]">
              <span>Enter to send · Shift+Enter for new line</span>
              {draftBody.length > 3500 && (
                <span className={isTooLong ? 'text-[#DC2626]' : 'text-[#6B7280]'}>
                  {draftBody.length}/{MAX_MESSAGE_LENGTH}
                </span>
              )}
            </div>
          </div>
        </div>
      )}
    </aside>
  )
}

export default ContextualChatPanel

