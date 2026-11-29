import { Navigate, createBrowserRouter } from 'react-router'
import { AppLayout } from './layouts/AppLayout'
import { RequireAuth, RequireCapability, RequireRole, RequireStaff } from './routes/guards'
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
    // Rider home: only the rider's own assigned vehicles.
    path: '/my',
    lazy: async () => {
      const { MyVehiclesPage } = await import('./pages/MyVehiclesPage')
      return {
        Component: () => (
          <RequireAuth>
            <MyVehiclesPage />
          </RequireAuth>
        ),
      }
    },
  },
  {
    element: (
      <RequireAuth>
        <RequireStaff>
          <AppLayout />
        </RequireStaff>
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
        path: 'map',
        lazy: async () => ({ Component: (await import('./pages/FleetMapPage')).FleetMapPage }),
      },
      {
        path: 'pipeline',
        lazy: async () => ({ Component: (await import('./pages/PipelinePage')).PipelinePage }),
      },
      {
        path: 'riders',
        lazy: async () => {
          const { RidersPage } = await import('./pages/RidersPage')
          return {
            Component: () => (
              <RequireRole role="operator">
                <RidersPage />
              </RequireRole>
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
