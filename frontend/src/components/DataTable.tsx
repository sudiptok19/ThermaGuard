// Reusable sortable + searchable table on TanStack Table v9 (headless) + shadcn table markup.
import { useState } from 'react'
import { useTable, type RowData } from '@tanstack/react-table'
import { features } from '@/lib/table'
import { ArrowDown, ArrowUp, ArrowUpDown, Search } from 'lucide-react'
import {
  Input,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/primitives'
import { cn } from '@/lib/utils'

interface Props<T extends RowData> {
  // Column defs from columnHelper<T>().columns([...]) — kept loosely typed at the boundary.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  columns: any
  data: T[]
  getRowId?: (row: T) => string
  onRowClick?: (row: T) => void
  rowClassName?: (row: T) => string | undefined
  searchPlaceholder?: string
  emptyText?: string
  initialSorting?: { id: string; desc: boolean }[]
  toolbar?: React.ReactNode
  ariaLabel: string
}

export function DataTable<T extends RowData>({
  columns,
  data,
  getRowId,
  onRowClick,
  rowClassName,
  searchPlaceholder,
  emptyText = 'Nothing to show.',
  initialSorting = [],
  toolbar,
  ariaLabel,
}: Props<T>) {
  const [globalFilter, setGlobalFilter] = useState('')
  const table = useTable({
    features,
    columns,
    data,
    getRowId: getRowId ? (row: T) => getRowId(row) : undefined,
    globalFilterFn: 'includesString',
    initialState: { sorting: initialSorting },
    state: { globalFilter },
    onGlobalFilterChange: (u: unknown) =>
      setGlobalFilter(typeof u === 'function' ? (u as (s: string) => string)(globalFilter) : String(u ?? '')),
  } as never)

  return (
    <div className="flex flex-col gap-3">
      {(searchPlaceholder || toolbar) && (
        <div className="flex flex-wrap items-center gap-2">
          {searchPlaceholder && (
            <div className="relative w-full max-w-xs">
              <Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground" />
              <Input
                value={globalFilter}
                onChange={(e) => setGlobalFilter(e.target.value)}
                placeholder={searchPlaceholder}
                className="pl-8"
                aria-label={searchPlaceholder}
              />
            </div>
          )}
          {toolbar}
        </div>
      )}
      <Table aria-label={ariaLabel}>
        <TableHeader>
          {table.getHeaderGroups().map((group) => (
            <TableRow key={group.id} className="hover:bg-transparent">
              {group.headers.map((header) => {
                const sortable = header.column.getCanSort()
                const dir = header.column.getIsSorted()
                const meta = header.column.columnDef.meta as { align?: 'right' } | undefined
                return (
                  <TableHead
                    key={header.id}
                    className={cn(meta?.align === 'right' && 'text-right')}
                    aria-sort={dir === 'asc' ? 'ascending' : dir === 'desc' ? 'descending' : undefined}
                  >
                    {header.isPlaceholder ? null : sortable ? (
                      <button
                        type="button"
                        onClick={header.column.getToggleSortingHandler()}
                        className={cn(
                          'inline-flex cursor-pointer items-center gap-1 hover:text-foreground',
                          meta?.align === 'right' && 'flex-row-reverse',
                        )}
                      >
                        <table.FlexRender header={header} />
                        {dir === 'asc' ? (
                          <ArrowUp className="size-3" />
                        ) : dir === 'desc' ? (
                          <ArrowDown className="size-3" />
                        ) : (
                          <ArrowUpDown className="size-3 opacity-40" />
                        )}
                      </button>
                    ) : (
                      <table.FlexRender header={header} />
                    )}
                  </TableHead>
                )
              })}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.length === 0 ? (
            <TableRow className="hover:bg-transparent">
              <TableCell
                colSpan={table.getAllLeafColumns().length}
                className="py-8 text-center text-muted-foreground"
              >
                {emptyText}
              </TableCell>
            </TableRow>
          ) : (
            table.getRowModel().rows.map((row) => (
              <TableRow
                key={row.id}
                className={cn(onRowClick && 'cursor-pointer', rowClassName?.(row.original as T))}
                onClick={onRowClick ? () => onRowClick(row.original as T) : undefined}
                onKeyDown={
                  onRowClick
                    ? (e) => (e.key === 'Enter' || e.key === ' ') && onRowClick(row.original as T)
                    : undefined
                }
                tabIndex={onRowClick ? 0 : undefined}
              >
                {row.getAllCells().map((cell) => {
                  const meta = cell.column.columnDef.meta as { align?: 'right' } | undefined
                  return (
                    <TableCell key={cell.id} className={cn(meta?.align === 'right' && 'text-right tabular')}>
                      <table.FlexRender cell={cell} />
                    </TableCell>
                  )
                })}
              </TableRow>
            ))
          )}
        </TableBody>
      </Table>
    </div>
  )
}
