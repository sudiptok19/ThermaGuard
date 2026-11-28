import { Navigate, createBrowserRouter } from 'react-router'
import { AppLayout } from './layouts/AppLayout'
import { RequireAuth, RequireCapability, RequireRole } from './routes/guards'
import { LoginPage } from './pages/LoginPage'
import { ChangePasswordPage } from './pages/ChangePasswordPage'
import { FleetPage } from './pages/FleetPage'
import { NotFoundPage } from './pages/NotFoundPage'

// Heavier pages (charts, admin tables) load on demand, so sign-in stays light.
export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    path: '/change-password',
    element: (
      <RequireAuth allowPendingPassword>
        <ChangePasswordPage />
      </RequireAuth>
    ),
  },
  {
    // SIMULATED rider app: a phone-sized page, outside the dashboard layout.
    path: '/rider/:vehicleId',
    lazy: async () => {
      const { RiderPage } = await import('./pages/RiderPage')
      return {
        Component: () => (
          <RequireAuth>
            <RiderPage />
          </RequireAuth>
        ),
      }
    },
  },
  {
    element: (
      <RequireAuth>
        <AppLayout />
      </RequireAuth>
    ),
    children: [
      { index: true, element: <Navigate to="/fleet" replace /> },
      { path: 'fleet', element: <FleetPage /> },
      {
        path: 'vehicles/:vehicleId',
        lazy: async () => ({ Component: (await import('./pages/VehiclePage')).VehiclePage }),
      },
      {
        path: 'incidents',
        lazy: async () => {
          const { IncidentsPage } = await import('./pages/IncidentsPage')
          return {
            Component: () => (
              <RequireCapability feature="incidents" label="Incident history">
                <IncidentsPage />
              </RequireCapability>
            ),
          }
        },
      },
      {
        path: 'admin/users',
        lazy: async () => {
          const { UsersPage } = await import('./pages/UsersPage')
          return {
            Component: () => (
              <RequireRole role="admin">
                <RequireCapability feature="userAdmin" label="User administration">
                  <UsersPage />
                </RequireCapability>
              </RequireRole>
            ),
          }
        },
      },
      {
        path: 'admin/api-keys',
        lazy: async () => {
          const { ApiKeysPage } = await import('./pages/ApiKeysPage')
          return {
            Component: () => (
              <RequireRole role="admin">
                <RequireCapability feature="apiKeys" label="API key management">
                  <ApiKeysPage />
                </RequireCapability>
              </RequireRole>
            ),
          }
        },
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
