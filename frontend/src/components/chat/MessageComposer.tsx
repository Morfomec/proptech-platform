import axios from 'axios'
import React, { useRef, useState } from 'react'
import { useSendMessage } from '../../hooks/useChat'
import { Button, useToast } from '../ui'

export interface MessageComposerProps {
  conversationId: string
  disabled?: boolean
  onSent?: () => void
}

const MAX_MESSAGE_LENGTH = 4000

function extractSendErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as
      | { message?: string; errors?: Record<string, string[] | string> }
      | undefined
    if (data?.errors && typeof data.errors === 'object') {
      const firstValue = Object.values(data.errors)[0]
      if (Array.isArray(firstValue) && firstValue[0]) {
        return String(firstValue[0])
      }
      if (typeof firstValue === 'string' && firstValue) {
        return firstValue
      }
    }
    if (data?.message) {
      return data.message
    }
  }
  return 'Failed to send message. Please try again.'
}

export const MessageComposer: React.FC<MessageComposerProps> = ({
  conversationId,
  disabled = false,
  onSent,
}) => {
  const [body, setBody] = useState('')
  const submittingRef = useRef(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const sendMessage = useSendMessage()
  const { toast } = useToast()

  const trimmedLength = body.trim().length
  const isTooLong = body.length > MAX_MESSAGE_LENGTH
  const isSubmitting = sendMessage.isPending
  const canSend = !disabled && !isSubmitting && trimmedLength > 0 && !isTooLong

  const handleSubmit = async () => {
    if (!canSend || submittingRef.current) {
      return
    }
    submittingRef.current = true
    try {
      await sendMessage.mutateAsync({
        conversationId,
        body,
      })
      setBody('')
      onSent?.()
    } catch (error) {
      toast.error(extractSendErrorMessage(error))
    } finally {
      submittingRef.current = false
      requestAnimationFrame(() => {
        textareaRef.current?.focus()
      })
    }
  }

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void handleSubmit()
    }
  }

  return (
    <div className="border-t border-[#D1D5DB] bg-white px-3.5 py-2.5">
      <div className="flex items-end gap-2">
        <textarea
          ref={textareaRef}
          value={body}
          onChange={(e) => setBody(e.target.value)}
          onKeyDown={handleKeyDown}
          rows={1}
          maxLength={MAX_MESSAGE_LENGTH}
          disabled={disabled || isSubmitting}
          placeholder="Write a message..."
          aria-label="Message input"
          className="min-h-[42px] max-h-28 flex-1 min-w-0 resize-none rounded-xl border border-[#D1D5DB] bg-white px-3.5 py-2.5 text-sm text-[#111827] placeholder:text-[#9CA3AF] focus:border-[#408A71] focus:outline-hidden focus:ring-2 focus:ring-[#408A71]/15 disabled:bg-gray-50 disabled:text-[#9CA3AF]"
        />

        <Button
          type="button"
          variant="primary"
          size="md"
          disabled={!canSend}
          isLoading={isSubmitting}
          onClick={() => void handleSubmit()}
          className="h-[42px] shrink-0 rounded-xl px-4 font-semibold"
        >
          Send
        </Button>
      </div>

      <div className="mt-1.5 flex items-center justify-between text-[11px] text-[#6B7280]">
        <span>Enter to send · Shift+Enter for new line</span>
        {body.length > 3500 && (
          <span className={isTooLong ? 'text-[#DC2626]' : 'text-[#6B7280]'}>
            {body.length}/{MAX_MESSAGE_LENGTH}
          </span>
        )}
      </div>
    </div>
  )
}

export default MessageComposer

