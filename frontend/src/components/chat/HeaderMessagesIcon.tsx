import React from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useConversations } from '../../hooks/useChat'

export interface HeaderMessagesIconProps {
  workspace?: 'owner' | 'tenant' | 'auto'
  className?: string
}

export const HeaderMessagesIcon: React.FC<HeaderMessagesIconProps> = ({
  workspace = 'auto',
  className = 'p-2',
}) => {
  const { user, isAuthenticated, isInitializing } = useAuth()

  const queryParams =
    workspace === 'owner'
      ? { ...(user?.is_tenant ? { role: 'owner' as const } : {}), page: 1, page_size: 50 }
      : workspace === 'tenant'
        ? { role: 'participant' as const, page: 1, page_size: 50 }
        : { page: 1, page_size: 50 }

  const { data } = useConversations(queryParams, {
    enabled: !isInitializing && isAuthenticated,
  })

  if (isInitializing || !isAuthenticated) {
    return null
  }

  const unreadOnPage = (data?.results ?? []).reduce(
    (sum, conv) => sum + conv.unread_count,
    0
  )

  const badgeText =
    unreadOnPage > 0
      ? data?.next
        ? `${unreadOnPage > 9 ? '9+' : unreadOnPage}+`
        : unreadOnPage > 9
          ? '9+'
          : String(unreadOnPage)
      : null

  const targetPath =
    workspace === 'owner'
      ? '/app/owner/messages'
      : workspace === 'tenant'
        ? '/app/tenant/messages'
        : user?.is_owner && !user?.is_tenant
          ? '/app/owner/messages'
          : '/app/tenant/messages'

  return (
    <Link
      to={targetPath}
      className={`relative text-[#6B7280] hover:text-[#111827] hover:bg-gray-100 rounded-xl transition-colors cursor-pointer inline-flex items-center justify-center ${className}`}
      title="Messages"
      aria-label={unreadOnPage > 0 ? `Messages (${unreadOnPage} unread)` : 'Messages'}
    >
      <svg
        className="w-5.5 h-5.5"
        xmlns="http://www.w3.org/2000/svg"
        fill="none"
        viewBox="0 0 24 24"
        stroke="currentColor"
        strokeWidth="2"
        aria-hidden="true"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"
        />
      </svg>
      {badgeText && (
        <span
          className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-[#DC2626] text-white text-[10px] font-medium flex items-center justify-center ring-2 ring-white tabular-nums"
          aria-hidden="true"
        >
          {badgeText}
        </span>
      )}
    </Link>
  )
}

export default HeaderMessagesIcon

