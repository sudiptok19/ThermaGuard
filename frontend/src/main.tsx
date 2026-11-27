import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { RouterProvider } from 'react-router'
import { Toaster } from 'sonner'
import './index.css'
import { router } from './router'
import { AuthBootstrap } from './routes/AuthBootstrap'
import { demoRequested } from './mocks/demo'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      retry: (count, err) => count < 2 && (err as { status?: number }).status !== 401,
      refetchOnWindowFocus: false,
    },
  },
})

// Offline demo playback must be running before the app makes its first request.
// If it fails we say so instead of quietly showing a live (possibly empty) dashboard.
let demoError: string | null = null
if (demoRequested()) {
  const { startDemo } = await import('./mocks/demo')
  await startDemo().catch((e: unknown) => {
    console.error('demo playback failed to start', e)
    demoError = e instanceof Error ? e.message : String(e)
  })
}

const root = createRoot(document.getElementById('root')!)
if (demoError) {
  root.render(
    <main className="mx-auto max-w-lg p-8 text-sm text-slate-700">
      <h1 className="mb-2 text-lg font-semibold text-slate-900">Offline demo couldn't start</h1>
      <p className="mb-4">{demoError}</p>
      <a className="font-medium text-emerald-700 underline" href="/?demo=0">
        Open the live dashboard instead
      </a>
    </main>,
  )
} else root.render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AuthBootstrap>
        <RouterProvider router={router} />
      </AuthBootstrap>
      <Toaster position="bottom-right" richColors closeButton />
    </QueryClientProvider>
  </StrictMode>,
)
