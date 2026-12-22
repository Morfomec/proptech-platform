import React, { useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../../hooks/useAuth'
import { useInitiateConversation } from '../../hooks/useChat'
import type { CreateConversationPayload } from '../../types/chat'
import { Button, useToast } from '../ui'

export interface MessageButtonProps {
  label: string
  propertyId?: string | null
  participantId?: string | null
  targetWorkspace: 'owner' | 'tenant'
  className?: string
}

export const MessageButton: React.FC<MessageButtonProps> = ({
  label,
  propertyId,
  participantId,
  targetWorkspace,
  className,
}) => {
  const navigate = useNavigate()
  const { user } = useAuth()
  const { toast } = useToast()
  const initiateConversation = useInitiateConversation()
  const pendingRef = useRef(false)

  if (!propertyId) {
    return null
  }
  if (targetWorkspace === 'owner' && !participantId) {
    return null
  }

  const handleClick = async () => {
    if (pendingRef.current || initiateConversation.isPending) {
      return
    }
    pendingRef.current = true
    try {
      const payload: CreateConversationPayload =
        targetWorkspace === 'owner'
          ? { property_id: propertyId, participant_id: participantId }
          : { property_id: propertyId }

      const response = await initiateConversation.mutateAsync(payload)
      const conversationId = response.data?.id
      if (!conversationId) {
        toast.error('Unable to open conversation. Please try again.')
        return
      }

      const basePath =
        targetWorkspace === 'owner'
          ? '/app/owner/messages'
          : user?.is_owner && !user?.is_tenant
            ? '/app/owner/messages'
            : '/app/tenant/messages'

      navigate(`${basePath}/${conversationId}`)
    } catch {
      toast.error('Unable to start conversation right now. Please try again.')
    } finally {
      pendingRef.current = false
    }
  }

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      isLoading={initiateConversation.isPending}
      disabled={initiateConversation.isPending}
      onClick={() => void handleClick()}
      className={className}
    >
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
      >
        <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
      </svg>
      <span>{initiateConversation.isPending ? 'Opening...' : label}</span>
    </Button>
  )
}

export default MessageButton

