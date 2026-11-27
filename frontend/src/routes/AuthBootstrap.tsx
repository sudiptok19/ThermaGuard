import { useEffect, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { setUnauthorizedHandler } from '@/api/http'
import { useAuth } from '@/stores/auth'

/** Resolve the session once at start-up; any later 401 signs the UI out and clears caches. */
export function AuthBootstrap({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  useEffect(() => {
    setUnauthorizedHandler(() => {
      useAuth.getState().sessionEnded()
      qc.clear()
    })
    void useAuth.getState().bootstrap()
    return () => setUnauthorizedHandler(null)
  }, [qc])
  return <>{children}</>
}
