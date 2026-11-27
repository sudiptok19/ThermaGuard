import { Link } from 'react-router'
import { Button } from '@/components/ui/button'

export function NotFoundPage() {
  return (
    <div className="mx-auto mt-16 max-w-md text-center">
      <p className="text-sm font-semibold text-primary">404</p>
      <h1 className="mt-1 text-xl font-semibold">Page not found</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        It may have moved, or it belongs to another organization.
      </p>
      <Button asChild className="mt-4">
        <Link to="/fleet">Back to fleet overview</Link>
      </Button>
    </div>
  )
}
