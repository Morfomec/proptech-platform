import React, { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useConversations } from '../../hooks/useChat'
import type { ChatRole } from '../../types/chat'
import { ChatThread } from './ChatThread'
import { ConversationList } from './ConversationList'

export interface ChatWorkspaceProps {
  role?: ChatRole
  basePath: string
}

export const ChatWorkspace: React.FC<ChatWorkspaceProps> = ({ role, basePath }) => {
  const { conversationId } = useParams<{ conversationId?: string }>()
  const navigate = useNavigate()
  const [searchQuery, setSearchQuery] = useState('')

  const {
    data: conversationsData,
    isLoading,
    isError,
    refetch,
  } = useConversations({ ...(role ? { role } : {}), page: 1, page_size: 50 })

  const conversations = (conversationsData?.results ?? []).filter(
    (conv) => conv.last_message_at !== null
  )
  const hasSelectedConversation = Boolean(conversationId)

  const handleSelectConversation = (id: string) => {
    navigate(`${basePath}/${id}`)
  }

  const handleBackToList = () => {
    navigate(basePath)
  }

  return (
    <div className="h-[calc(100vh-10rem)] min-h-[540px] overflow-hidden rounded-xl border border-[#D1D5DB] bg-white md:grid md:grid-cols-[340px_1fr] xl:grid-cols-[380px_1fr]">
      {/* Left Pane: Conversation List */}
      <div
        className={`h-full min-h-0 ${
          hasSelectedConversation ? 'hidden md:block' : 'block'
        }`}
      >
        <ConversationList
          conversations={conversations}
          selectedId={conversationId}
          onSelect={handleSelectConversation}
          isLoading={isLoading}
          isError={isError}
          onRetry={() => void refetch()}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
        />
      </div>

      {/* Right Pane: Active Thread */}
      <div
        className={`h-full min-h-0 min-w-0 ${
          hasSelectedConversation ? 'block' : 'hidden md:block'
        }`}
      >
        {conversationId ? (
          <ChatThread conversationId={conversationId} onBack={handleBackToList} />
        ) : (
          <div className="flex h-full items-center justify-center bg-[#F9FAFB] p-6 text-center">
            <div className="max-w-xs">
              <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full border border-[#E5E7EB] bg-white text-[#6B7280]">
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  width="20"
                  height="20"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                </svg>
              </div>
              <p className="mt-3 text-sm font-medium text-[#111827]">
                Select a conversation
              </p>
              <p className="mt-1 text-xs text-[#6B7280]">
                Choose a conversation from the list to view messages and reply.
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default ChatWorkspace

