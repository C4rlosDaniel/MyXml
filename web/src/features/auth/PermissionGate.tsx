import type { ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import { canAccess } from '@/lib/permissions'
import { useAuth } from './AuthProvider'

export function PermissionGate({
  module,
  children,
}: {
  module: string
  children: ReactNode
}) {
  const { profile } = useAuth()
  if (!canAccess(profile, module)) return <Navigate to="/" replace />
  return <>{children}</>
}

export function StaffGate({ children }: { children: ReactNode }) {
  const { profile } = useAuth()
  if (profile?.role !== 'admin' && profile?.role !== 'gestor') {
    return <Navigate to="/" replace />
  }
  return <>{children}</>
}
