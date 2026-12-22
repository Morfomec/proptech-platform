import React, { useMemo } from 'react'
import type { ConversationSummary } from '../../types/chat'
import { getMediaUrl } from '../../utils/imageUrl'
import { Button } from '../ui'

export interface ConversationListProps {
  conversations: ConversationSummary[]
  selectedId?: string
  onSelect: (conversationId: string) => void
  isLoading: boolean
  isError: boolean
  onRetry: () => void
  searchQuery: string
  onSearchChange: (query: string) => void
}

function formatConversationTimestamp(iso: string | null): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''

  const now = new Date()
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()

  if (sameDay) {
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  }

  return date.toLocaleDateString([], { day: 'numeric', month: 'short' })
}

export const ConversationList: React.FC<ConversationListProps> = ({
  conversations,
  selectedId,
  onSelect,
  isLoading,
  isError,
  onRetry,
  searchQuery,
  onSearchChange,
}) => {
  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    if (!q) return conversations
    return conversations.filter((conv) => {
      return (
        conv.counterpart.full_name.toLowerCase().includes(q) ||
        conv.property.title.toLowerCase().includes(q) ||
        conv.last_message_preview.toLowerCase().includes(q)
      )
    })
  }, [conversations, searchQuery])

  return (
    <div className="flex h-full flex-col border-r border-[#D1D5DB] bg-white">
      {/* Search Header */}
      <div className="border-b border-[#D1D5DB] p-3">
        <div className="relative">
          <svg
            xmlns="http://www.w3.org/2000/svg"
            width="15"
            height="15"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#9CA3AF]"
          >
            <circle cx="11" cy="11" r="8" />
            <path d="m21 21-4.3-4.3" />
          </svg>
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search conversations..."
            aria-label="Search conversations"
            className="w-full rounded-lg border border-[#D1D5DB] bg-[#F9FAFB] py-2 pl-9 pr-3 text-sm text-[#111827] placeholder:text-[#9CA3AF] focus:border-[#408A71] focus:bg-white focus:outline-hidden focus:ring-2 focus:ring-[#408A71]/15"
          />
        </div>
      </div>

      {/* Conversation Items */}
      <div className="flex-1 overflow-y-auto">
        {isLoading && (
          <div className="space-y-3 p-3" aria-label="Loading conversations">
            {Array.from({ length: 5 }).map((_, idx) => (
              <div key={idx} className="flex items-start gap-3 p-2 animate-pulse">
                <div className="h-10 w-10 shrink-0 rounded-full bg-gray-200" />
                <div className="flex-1 space-y-2">
                  <div className="h-3.5 w-2/3 rounded bg-gray-200" />
                  <div className="h-3 w-1/2 rounded bg-gray-100" />
                  <div className="h-3 w-5/6 rounded bg-gray-100" />
                </div>
              </div>
            ))}
          </div>
        )}

        {!isLoading && isError && (
          <div className="p-6 text-center">
            <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-red-50 text-[#DC2626]">
              <svg
                xmlns="http://www.w3.org/2000/svg"
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <circle cx="12" cy="12" r="10" />
                <line x1="12" x2="12" y1="8" y2="12" />
                <line x1="12" x2="12.01" y1="16" y2="16" />
              </svg>
            </div>
            <p className="mt-2.5 text-sm font-medium text-[#111827]">
              Unable to load conversations
            </p>
            <p className="mt-1 text-xs text-[#6B7280]">
              We couldn&apos;t reach the messaging service. Please try again.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onRetry}
              className="mt-3"
            >
              Try again
            </Button>
          </div>
        )}

        {!isLoading && !isError && filtered.length === 0 && (
          <div className="px-4 py-12 text-center">
            <p className="text-sm font-medium text-[#111827]">
              {searchQuery.trim()
                ? 'No matching conversations'
                : 'No conversations yet'}
            </p>
            <p className="mt-1 text-xs text-[#6B7280]">
              {searchQuery.trim()
                ? 'Try searching by name or property title.'
                : 'Messages about properties, applications, and tenancies will appear here.'}
            </p>
          </div>
        )}

        {!isLoading &&
          !isError &&
          filtered.map((conv) => {
            const isSelected = conv.id === selectedId
            const hasUnread = conv.unread_count > 0
            const avatarSrc = getMediaUrl(conv.counterpart.profile_image)
            const propertyThumb = getMediaUrl(conv.property.primary_image_url)

            return (
              <button
                key={conv.id}
                type="button"
                onClick={() => onSelect(conv.id)}
                className={`w-full text-left px-4 py-3.5 flex items-center gap-3.5 transition-colors border-l-[3px] border-b border-b-[#E5E7EB] cursor-pointer ${
                  isSelected
                    ? 'bg-[#F4F8F6] border-l-[#408A71]'
                    : hasUnread
                      ? 'bg-[#FCFEFD] border-l-transparent hover:bg-[#F9FAFB]'
                      : 'bg-white border-l-transparent hover:bg-[#F9FAFB]'
                }`}
              >
                {/* Property Thumbnail + Overlapping Counterpart Avatar */}
                <div className="relative h-12 w-12 shrink-0">
                  {propertyThumb ? (
                    <img
                      src={propertyThumb}
                      alt={conv.property.title}
                      className="h-12 w-12 rounded-xl object-cover border border-[#D1D5DB]"
                    />
                  ) : (
                    <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-[#D1D5DB] bg-[#F3F4F6] text-[#9CA3AF]">
                      <svg
                        xmlns="http://www.w3.org/2000/svg"
                        width="18"
                        height="18"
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

                  <div className="absolute -bottom-1 -right-1 flex h-6 w-6 items-center justify-center overflow-hidden rounded-full bg-[#408A71] text-[10px] font-semibold leading-none text-white ring-2 ring-white">
                    {avatarSrc ? (
                      <img
                        src={avatarSrc}
                        alt={conv.counterpart.full_name}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <span>
                        {(conv.counterpart.full_name || 'U').trim().charAt(0).toUpperCase()}
                      </span>
                    )}
                  </div>
                </div>

                {/* Conversation Details */}
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-medium text-[#111827]">
                      {conv.counterpart.full_name}
                    </span>
                    <span
                      className={`shrink-0 text-[11px] tabular-nums ${
                        hasUnread ? 'font-medium text-[#408A71]' : 'text-[#6B7280]'
                      }`}
                    >
                      {formatConversationTimestamp(
                        conv.last_message_at ?? conv.created_at
                      )}
                    </span>
                  </div>

                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="inline-flex items-center rounded-md bg-[#ECF5F2] px-1.5 py-0.5 text-[11px] font-medium text-[#1A4D38] truncate max-w-full">
                      {conv.property.title}
                    </span>
                  </div>

                  <div className="flex items-center justify-between gap-2 pt-0.5">
                    <p
                      className={`truncate text-xs ${
                        hasUnread ? 'font-medium text-[#111827]' : 'text-[#6B7280]'
                      }`}
                    >
                      {conv.last_message_preview || 'No messages yet'}
                    </p>
                    {hasUnread && (
                      <span
                        className="inline-flex h-5 min-w-[20px] shrink-0 items-center justify-center rounded-full bg-[#DC2626] px-1.5 text-[11px] font-medium text-white tabular-nums"
                        aria-label={`${conv.unread_count} unread messages`}
                      >
                        {conv.unread_count > 99 ? '99+' : conv.unread_count}
                      </span>
                    )}
                  </div>
                </div>
              </button>
            )
          })}
      </div>
    </div>
  )
}

export default ConversationList

