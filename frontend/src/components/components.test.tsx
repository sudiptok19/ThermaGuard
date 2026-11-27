import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RouterProvider, createMemoryRouter } from 'react-router'
import { StateBadge } from './StateBadge'
import { LoginPage } from '@/pages/LoginPage'
import { RequireAuth, RequireRole } from '@/routes/guards'
import { useAuth } from '@/stores/auth'
import type { Me } from '@/types/contracts'

const me = (over: Partial<Me> = {}): Me => ({
  user_id: 'usr_1',
  email: 'viewer@acme.example',
  display_name: 'Viewer',
  role: 'viewer',
  org_id: 'org_1',
  org_name: 'Acme',
  must_change_password: false,
  csrf_token: 'c',
  ...over,
})

function renderAt(path: string, routes: Parameters<typeof createMemoryRouter>[0]) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(<RouterProvider router={router} />)
  return router
}

describe('StateBadge', () => {
  it('always shows a text label (never color alone)', () => {
    render(<StateBadge state="SENSOR_FAULT" />)
    expect(screen.getByText('Sensor fault / Unknown')).toBeInTheDocument()
  })
})

describe('route guards', () => {
  beforeEach(() => useAuth.setState({ status: 'anonymous', me: null }))

  it('sends anonymous users to /login with the return path', () => {
    const router = renderAt('/incidents', [
      { path: '/login', element: <p>login</p> },
      { path: '/incidents', element: <RequireAuth><p>secret</p></RequireAuth> },
    ])
    expect(screen.getByText('login')).toBeInTheDocument()
    expect(router.state.location.search).toBe('?next=%2Fincidents')
  })

  it('forces a pending temporary password to be changed first', () => {
    useAuth.setState({ status: 'authenticated', me: me({ must_change_password: true }) })
    renderAt('/fleet', [
      { path: '/change-password', element: <p>change it</p> },
      { path: '/fleet', element: <RequireAuth><p>fleet</p></RequireAuth> },
    ])
    expect(screen.getByText('change it')).toBeInTheDocument()
  })

  it('hides admin pages from non-admins', () => {
    useAuth.setState({ status: 'authenticated', me: me({ role: 'operator' }) })
    renderAt('/admin', [{ path: '/admin', element: <RequireRole role="admin"><p>users</p></RequireRole> }])
    expect(screen.queryByText('users')).not.toBeInTheDocument()
    expect(screen.getByText(/don't have access/i)).toBeInTheDocument()
  })
})

describe('LoginPage', () => {
  beforeEach(() => useAuth.setState({ status: 'anonymous', me: null }))

  it('validates input before calling the API', async () => {
    const login = vi.fn()
    useAuth.setState({ login })
    renderAt('/login', [{ path: '/login', element: <LoginPage /> }])
    await userEvent.type(screen.getByLabelText('Work e-mail'), 'not-an-email')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByText('Enter a valid work e-mail')).toBeInTheDocument()
    expect(screen.getByText('Enter your password')).toBeInTheDocument()
    expect(login).not.toHaveBeenCalled()
  })

  it('shows the server error message on failed sign-in', async () => {
    const { ApiError } = await import('@/api/http')
    useAuth.setState({ login: vi.fn().mockRejectedValue(new ApiError(401, 'invalid e-mail or password')) })
    renderAt('/login', [{ path: '/login', element: <LoginPage /> }])
    await userEvent.type(screen.getByLabelText('Work e-mail'), 'admin@acme.example')
    await userEvent.type(screen.getByLabelText('Password'), 'wrong-password')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('invalid e-mail or password')
  })
})
