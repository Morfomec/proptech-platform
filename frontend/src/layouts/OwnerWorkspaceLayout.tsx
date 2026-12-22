import React, { useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { OwnerSidebar } from '../components/owner/OwnerSidebar'
import { OwnerHeader } from '../components/owner/OwnerHeader'

/**
 * OwnerWorkspaceLayout
 * Dedicated application layout for authenticated property owners.
 * Features persistent desktop sidebar, responsive mobile drawer, and dedicated header.
 */
export const OwnerWorkspaceLayout: React.FC = () => {
  const [isSidebarOpen, setIsSidebarOpen] = useState(false)
  const location = useLocation()
  const isFullWidthPage = location.pathname.startsWith('/app/owner/messages')

  return (
    <div className="min-h-screen bg-white text-[#111827] flex flex-col">
      {/* Sidebar (Desktop persistent + Mobile slide-over) */}
      <OwnerSidebar
        isOpen={isSidebarOpen}
        onClose={() => setIsSidebarOpen(false)}
      />

      {/* Main Content Area (offset by 64px on lg displays) */}
      <div className="flex-1 flex flex-col lg:pl-64">
        {/* Workspace Top Header */}
        <OwnerHeader onOpenSidebar={() => setIsSidebarOpen(true)} />

        {/* Dynamic Nested Content */}
        <main
          className={`flex-1 w-full ${
            isFullWidthPage
              ? 'p-4 sm:p-5 lg:p-6'
              : 'p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto'
          }`}
        >
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export default OwnerWorkspaceLayout

