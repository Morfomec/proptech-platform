import React from 'react'
import { ChatWorkspace } from '../../components/chat/ChatWorkspace'

export const TenantMessagesPage: React.FC = () => {
  return (
    <div className="space-y-4">
      <div className="border-b border-[#E5E7EB] pb-3.5">
        <h1 className="text-xl font-medium tracking-tight text-[#111827] mb-0">
          Messages
        </h1>
      </div>

      <ChatWorkspace role="participant" basePath="/app/tenant/messages" />
    </div>
  )
}

export default TenantMessagesPage

