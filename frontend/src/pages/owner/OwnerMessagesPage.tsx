import React from 'react'
import { ChatWorkspace } from '../../components/chat/ChatWorkspace'
import { useAuth } from '../../hooks/useAuth'

export const OwnerMessagesPage: React.FC = () => {
  const { user } = useAuth()
  const listRole = user?.is_tenant ? 'owner' : undefined

  return (
    <div className="space-y-4">
      <div className="border-b border-[#E5E7EB] pb-3.5">
        <h1 className="text-xl font-medium tracking-tight text-[#111827] mb-0">
          Messages
        </h1>
      </div>

      <ChatWorkspace role={listRole} basePath="/app/owner/messages" />
    </div>
  )
}

export default OwnerMessagesPage

