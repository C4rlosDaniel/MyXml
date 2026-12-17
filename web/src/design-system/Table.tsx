import { GripVertical } from 'lucide-react'
import {
  memo,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react'
import { cn } from '@/lib/utils'
import { Skeleton } from './Skeleton'

export interface Column<T> {
  key: string
  header: string
  render: (row: T) => ReactNode
  /** Conteúdo customizado no cabeçalho (ex.: checkbox de seleção) */
  headerRender?: () => ReactNode
  /** Nome acessível do cabeçalho quando `header` é vazio ou curto demais */
  ariaLabel?: string
  headerClassName?: string
  cellClassName?: string
  /** Classes aplicadas ao valor quando a tabela vira card no celular */
  mobileValueClassName?: string
  /** Largura inicial/fixa do cabeçalho e da célula (px) */
  size?: number
  /** Largura mínima ao redimensionar (padrão 80px) */
  minSize?: number
  /** Largura máxima ao redimensionar (padrão 640px) */
  maxSize?: number
  /** Permite reordenar a coluna arrastando o título ou com Alt + setas */
  draggable?: boolean
  /** Exibe o divisor redimensionável na borda direita do cabeçalho */
  resizable?: boolean
}

export type ColumnDropSide = 'before' | 'after'

export interface TableProps<T> {
  columns: Column<T>[]
  data: T[]
  rowKey: (row: T) => string
  empty?: ReactNode
  isLoading?: boolean
  className?: string
  /** Chamado ao soltar uma coluna sobre outra (ou mover via teclado) */
  onColumnReorder?: (fromKey: string, toKey: string, side: ColumnDropSide) => void
  /** Chamado ao terminar um redimensionamento de coluna */
  onColumnResize?: (key: string, width: number) => void
}

interface DropTarget {
  key: string
  side: ColumnDropSide
}

interface DragSession {
  key: string
  pointerId: number | undefined
  startX: number
  startY: number
  lastX: number
  lastY: number
  touch: boolean
  active: boolean
  cancelled: boolean
  timer: number | null
  target: HTMLTableCellElement
  cleanup: () => void
}

interface TableRowsProps<T> {
  columns: Column<T>[]
  data: T[]
  rowKey: (row: T) => string
}

function TableRowsComponent<T>({ columns, data, rowKey }: TableRowsProps<T>) {
  return (
    <tbody>
      {data.map((row) => (
        <tr
          key={rowKey(row)}
          className="border-b border-line transition-colors last:border-0 hover:bg-hover"
        >
          {columns.map((column) => (
            <td
              key={column.key}
              data-col-key={column.key}
              className={cn('h-11 overflow-hidden px-4 align-middle text-txt-secondary', column.cellClassName)}
            >
              {column.render(row)}
            </td>
          ))}
        </tr>
      ))}
    </tbody>
  )
}

const TableRows = memo(TableRowsComponent) as typeof TableRowsComponent

function TableMobileCardsComponent<T>({ columns, data, rowKey }: TableRowsProps<T>) {
  return (
    <div className="space-y-2 md:hidden">
      {data.map((row, index) => (
        <div
          key={rowKey(row)}
          className="surface stagger-item p-3"
          style={{ animationDelay: `${index * 30}ms` }}
        >
          {columns.map((column) => (
            <div key={column.key} className="flex items-start justify-between gap-3 py-0.5">
              <span className="shrink-0 text-[11px] font-medium text-txt-muted">{column.header}</span>
              <span className={cn('min-w-0 text-right text-xs text-txt-primary', column.mobileValueClassName)}>
                {column.render(row)}
              </span>
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}

const TableMobileCards = memo(TableMobileCardsComponent) as typeof TableMobileCardsComponent

export function Table<T>({
  columns,
  data,
  rowKey,
  empty,
  isLoading = false,
  className,
  onColumnReorder,
  onColumnResize,
}: TableProps<T>) {
  const [draggingKey, setDraggingKey] = useState<string | null>(null)
  const [dropTarget, setDropTarget] = useState<DropTarget | null>(null)

  const tableRef = useRef<HTMLTableElement | null>(null)
  const headerRefs = useRef(new Map<string, HTMLTableCellElement>())
  const colRefs = useRef(new Map<string, HTMLTableColElement>())
  const dragSessionRef = useRef<DragSession | null>(null)
  const rowOperationCleanupRef = useRef<(() => void) | null>(null)
  const justDraggedRef = useRef(false)
  const pendingRectsRef = useRef<Map<string, DOMRect> | null>(null)

  const allSized = columns.length > 0 && columns.every((column) => typeof column.size === 'number')
  const totalWidth = allSized
    ? columns.reduce((sum, column) => sum + (column.size ?? 0), 0)
    : undefined
  const orderKey = columns.map((column) => column.key).join('|')

  useEffect(() => () => {
    dragSessionRef.current?.cleanup()
    rowOperationCleanupRef.current?.()
  }, [])

  function clearPendingRects(rects: Map<string, DOMRect>) {
    window.setTimeout(() => {
      if (pendingRectsRef.current === rects) pendingRectsRef.current = null
    }, 220)
  }

  function captureHeaderRects() {
    const rects = new Map<string, DOMRect>()
    headerRefs.current.forEach((element, key) => {
      rects.set(key, element.getBoundingClientRect())
    })
    pendingRectsRef.current = rects
    clearPendingRects(rects)
  }

  useLayoutEffect(() => {
    const oldRects = pendingRectsRef.current
    if (!oldRects) return
    pendingRectsRef.current = null
    if (
      typeof window !== 'undefined'
      && typeof window.matchMedia === 'function'
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      return
    }
    oldRects.forEach((oldRect, key) => {
      const element = headerRefs.current.get(key)
      if (!element) return
      const newRect = element.getBoundingClientRect()
      const deltaX = oldRect.left - newRect.left
      if (Math.abs(deltaX) < 1) return
      if (typeof element.animate === 'function') {
        element.animate(
          [{ transform: `translateX(${deltaX}px)` }, { transform: 'translateX(0)' }],
          { duration: 180, easing: 'cubic-bezier(0.2, 0, 0, 1)' },
        )
      }
    })
  }, [orderKey])

  function computeDropTarget(dragKey: string, clientX: number): DropTarget | null {
    const candidates = columns.filter((column) => column.draggable && column.key !== dragKey)
    if (!candidates.length) return null
    let last: DropTarget | null = null
    for (const column of candidates) {
      const element = headerRefs.current.get(column.key)
      if (!element) continue
      const rect = element.getBoundingClientRect()
      // Elementos sem layout (ex.: ambiente de teste) não servem de alvo.
      if (rect.width <= 0) continue
      if (clientX < rect.left + rect.width / 2) {
        return { key: column.key, side: 'before' }
      }
      last = { key: column.key, side: 'after' }
    }
    return last
  }

  function wouldReorder(fromKey: string, toKey: string, side: ColumnDropSide) {
    const keys = columns.map((column) => column.key)
    const fromIndex = keys.indexOf(fromKey)
    const toIndex = keys.indexOf(toKey)
    if (fromIndex < 0 || toIndex < 0 || fromKey === toKey) return false
    const next = keys.filter((key) => key !== fromKey)
    const targetIndex = next.indexOf(toKey)
    if (targetIndex < 0) return false
    next.splice(side === 'before' ? targetIndex : targetIndex + 1, 0, fromKey)
    return next.some((key, index) => key !== keys[index])
  }

  function handleHeaderPointerDown(key: string, event: ReactPointerEvent<HTMLTableCellElement>) {
    if (!onColumnReorder) return
    if (event.pointerType === 'mouse' && event.button !== 0) return
    if (event.pointerType === 'touch' && event.isPrimary === false) return

    dragSessionRef.current?.cleanup()

    const target = event.currentTarget
    const pointerId = event.pointerId
    const session: DragSession = {
      key,
      pointerId,
      startX: event.clientX,
      startY: event.clientY,
      lastX: event.clientX,
      lastY: event.clientY,
      touch: event.pointerType === 'touch',
      active: false,
      cancelled: false,
      timer: null,
      target,
      cleanup: () => {},
    }

    const preventTouchScroll = (touchEvent: TouchEvent) => {
      if (session.active && touchEvent.cancelable) touchEvent.preventDefault()
    }

    const startDrag = () => {
      if (session.active || session.cancelled) return
      session.active = true
      if (session.timer !== null) {
        window.clearTimeout(session.timer)
        session.timer = null
      }
      justDraggedRef.current = true
      setDraggingKey(key)
      try {
        target.setPointerCapture(pointerId)
      } catch {
        // captura opcional (jsdom/alguns navegadores)
      }
      setDropTarget(computeDropTarget(key, session.lastX))
      document.body.style.userSelect = 'none'
      if (session.touch) {
        window.addEventListener('touchmove', preventTouchScroll, { passive: false })
      }
    }

    const cleanup = () => {
      if (session.timer !== null) {
        window.clearTimeout(session.timer)
        session.timer = null
      }
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onCancel)
      window.removeEventListener('touchmove', preventTouchScroll)
      if (dragSessionRef.current === session) dragSessionRef.current = null
    }

    const onMove = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return
      session.lastX = ev.clientX
      session.lastY = ev.clientY
      if (session.cancelled) return
      if (!session.active) {
        const dx = Math.abs(ev.clientX - session.startX)
        const dy = Math.abs(ev.clientY - session.startY)
        if (session.touch) {
          // Movimento antes do long press cancela o arraste e preserva a rolagem.
          if (dx > 8 || dy > 8) {
            session.cancelled = true
            if (session.timer !== null) {
              window.clearTimeout(session.timer)
              session.timer = null
            }
          }
          return
        }
        if (dx < 6 && dy < 6) return
        startDrag()
      }
      if (!session.active) return
      if (ev.cancelable) ev.preventDefault()
      const next = computeDropTarget(key, ev.clientX)
      setDropTarget((previous) => (
        previous?.key === next?.key && previous?.side === next?.side ? previous : next
      ))
    }

    const onUp = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return
      if (session.active) {
        const finalTarget = computeDropTarget(key, ev.clientX)
        if (finalTarget && wouldReorder(key, finalTarget.key, finalTarget.side)) {
          captureHeaderRects()
          onColumnReorder?.(key, finalTarget.key, finalTarget.side)
        }
        setDraggingKey(null)
        setDropTarget(null)
        document.body.style.userSelect = ''
        window.setTimeout(() => { justDraggedRef.current = false }, 0)
      } else if (session.timer !== null) {
        window.clearTimeout(session.timer)
        session.timer = null
      }
      cleanup()
    }

    const onCancel = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return
      if (session.active) {
        setDraggingKey(null)
        setDropTarget(null)
        document.body.style.userSelect = ''
        window.setTimeout(() => { justDraggedRef.current = false }, 0)
      }
      cleanup()
    }

    session.cleanup = cleanup
    dragSessionRef.current = session
    if (session.touch) {
      session.timer = window.setTimeout(() => startDrag(), 380)
    }
    window.addEventListener('pointermove', onMove, { passive: false })
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onCancel)
  }

  function handleHeaderKeyDown(column: Column<T>, event: KeyboardEvent<HTMLTableCellElement>) {
    if (!onColumnReorder || !column.draggable || !event.altKey) return
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    const movable = columns.filter((item) => item.draggable)
    const index = movable.findIndex((item) => item.key === column.key)
    if (index < 0) return
    const targetIndex = event.key === 'ArrowLeft' ? index - 1 : index + 1
    if (targetIndex < 0 || targetIndex >= movable.length) return
    event.preventDefault()
    event.stopPropagation()
    const target = movable[targetIndex]
    const side: ColumnDropSide = event.key === 'ArrowLeft' ? 'before' : 'after'
    if (!wouldReorder(column.key, target.key, side)) return
    captureHeaderRects()
    onColumnReorder(column.key, target.key, side)
  }

  function handleResizePointerDown(column: Column<T>, event: ReactPointerEvent<HTMLSpanElement>) {
    if (!onColumnResize) return
    event.preventDefault()
    event.stopPropagation()

    const pointerId = event.pointerId
    const startX = event.clientX
    const th = headerRefs.current.get(column.key)
    const colElement = colRefs.current.get(column.key)
    const tableElement = tableRef.current
    const measuredWidth = th?.getBoundingClientRect().width || column.size || 160
    const startWidth = measuredWidth > 0 ? measuredWidth : 160
    const minSize = column.minSize ?? 80
    const maxSize = column.maxSize ?? 640
    const baseTableWidth = allSized
      ? totalWidth ?? 0
      : tableElement?.getBoundingClientRect().width ?? 0
    let nextWidth = Math.round(Math.max(minSize, Math.min(maxSize, startWidth)))

    try {
      event.currentTarget.setPointerCapture(pointerId)
    } catch {
      // captura opcional
    }

    const previousCursor = document.body.style.cursor
    const previousUserSelect = document.body.style.userSelect
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'

    const cleanup = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onCancel)
      document.body.style.cursor = previousCursor
      document.body.style.userSelect = previousUserSelect
      if (rowOperationCleanupRef.current === cleanup) rowOperationCleanupRef.current = null
    }

    const onMove = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return
      nextWidth = Math.round(Math.max(minSize, Math.min(maxSize, startWidth + (ev.clientX - startX))))
      if (colElement) colElement.style.width = `${nextWidth}px`
      if (tableElement && baseTableWidth > 0) {
        tableElement.style.width = `${Math.max(320, baseTableWidth + (nextWidth - startWidth))}px`
      }
    }

    const finish = (ev: PointerEvent | null, commit: boolean) => {
      if (ev && ev.pointerId !== pointerId) return
      cleanup()
      if (commit && Math.round(nextWidth) !== Math.round(startWidth)) {
        onColumnResize?.(column.key, nextWidth)
      } else if (!commit) {
        if (colElement && column.size) colElement.style.width = `${column.size}px`
        if (tableElement && baseTableWidth > 0) tableElement.style.width = `${baseTableWidth}px`
      }
    }

    const onUp = (ev: PointerEvent) => finish(ev, true)
    const onCancel = (ev: PointerEvent) => finish(ev, false)

    rowOperationCleanupRef.current?.()
    rowOperationCleanupRef.current = cleanup
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onCancel)
  }

  if (isLoading) {
    return (
      <div className={cn('space-y-2', className)} aria-busy="true" aria-label="Carregando">
        {Array.from({ length: 5 }).map((_, index) => (
          <Skeleton key={index} className="h-11 w-full rounded-sm" />
        ))}
      </div>
    )
  }

  if (data.length === 0) return <>{empty}</>

  const hasResizableColumns = Boolean(onColumnResize) && columns.some((column) => column.resizable)

  return (
    <>
      {/* Desktop: tabela densa com cabeçalho fixo */}
      <div className={cn('surface max-h-[70vh] overflow-auto', className)}>
        <table
          ref={tableRef}
          className={cn(
            'w-full border-collapse text-left text-sm',
            allSized && 'table-fixed',
          )}
          style={allSized && totalWidth ? ({ width: totalWidth } as CSSProperties) : undefined}
        >
          <colgroup>
            {columns.map((column) => (
              <col
                key={column.key}
                ref={(element) => {
                  if (element) colRefs.current.set(column.key, element)
                  else colRefs.current.delete(column.key)
                }}
                style={column.size ? ({ width: column.size } as CSSProperties) : undefined}
              />
            ))}
          </colgroup>
          <thead className="sticky top-0 z-10 bg-subtle">
            <tr className="border-b border-line">
              {columns.map((column) => {
                const label = column.ariaLabel ?? column.header ?? column.key
                const dragEnabled = Boolean(onColumnReorder && column.draggable)
                const resizeEnabled = Boolean(onColumnResize && column.resizable)
                const dragging = draggingKey === column.key
                const showDivider = resizeEnabled || (hasResizableColumns && column.key !== columns[columns.length - 1]?.key)
                const isLast = column.key === columns[columns.length - 1]?.key
                return (
                  <th
                    key={column.key}
                    ref={(element) => {
                      if (element) headerRefs.current.set(column.key, element)
                      else headerRefs.current.delete(column.key)
                    }}
                    scope="col"
                    data-col-key={column.key}
                    tabIndex={dragEnabled ? 0 : undefined}
                    aria-grabbed={dragEnabled ? dragging : undefined}
                    aria-label={dragEnabled
                      ? `${label}. Arraste para mover ou use Alt + setas esquerda e direita para reordenar.`
                      : label || undefined}
                    title={dragEnabled ? 'Arraste para mover' : undefined}
                    onPointerDown={dragEnabled ? (event) => handleHeaderPointerDown(column.key, event) : undefined}
                    onClickCapture={dragEnabled ? (event) => {
                      if (justDraggedRef.current) {
                        event.preventDefault()
                        event.stopPropagation()
                        justDraggedRef.current = false
                      }
                    } : undefined}
                    onKeyDown={dragEnabled ? (event) => handleHeaderKeyDown(column, event) : undefined}
                    className={cn(
                      'group/th relative whitespace-nowrap px-4 py-3 text-xs font-semibold text-txt-muted',
                      dragEnabled && 'cursor-grab select-none transition-[opacity,box-shadow] duration-150 active:cursor-grabbing focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent',
                      dragging && 'z-20 cursor-grabbing opacity-60 shadow-[0_2px_10px_rgba(15,23,42,0.12)]',
                      column.headerClassName,
                    )}
                  >
                    <div className="flex min-w-0 items-center gap-1 overflow-hidden">
                      {dragEnabled && (
                        <GripVertical
                          aria-hidden="true"
                          data-testid={`drag-handle-${column.key}`}
                          className={cn(
                            'h-3.5 w-3.5 shrink-0 text-txt-muted transition-opacity duration-150',
                            dragging ? 'opacity-100' : 'opacity-0 group-hover/th:opacity-100 group-focus-within/th:opacity-100',
                          )}
                        />
                      )}
                      <span className="min-w-0 flex-1 overflow-hidden">
                        {column.headerRender ? column.headerRender() : column.header}
                      </span>
                    </div>

                    {showDivider && (
                      resizeEnabled ? (
                        <span
                          role="separator"
                          aria-orientation="vertical"
                          aria-label={`Redimensionar coluna ${label}`}
                          title="Arraste para redimensionar"
                          onPointerDown={(event) => handleResizePointerDown(column, event)}
                          onClick={(event) => event.stopPropagation()}
                          className="group/resize absolute right-0 top-0 z-20 flex h-full w-2 cursor-col-resize touch-none select-none items-center justify-center"
                        >
                          <span className="pointer-events-none h-[60%] w-px bg-line transition-colors duration-150 group-hover/resize:bg-txt-muted" />
                        </span>
                      ) : !isLast ? (
                        <span
                          aria-hidden="true"
                          className="pointer-events-none absolute right-0 top-1/2 h-[60%] w-px -translate-y-1/2 bg-line"
                        />
                      ) : null
                    )}

                    {dropTarget?.key === column.key && (
                      <span
                        data-testid="column-drop-indicator"
                        aria-hidden="true"
                        className={cn(
                          'pointer-events-none absolute top-0 z-30 h-full w-0.5 bg-blue-500',
                          dropTarget.side === 'before' ? '-left-px' : '-right-px',
                        )}
                      />
                    )}
                  </th>
                )
              })}
            </tr>
          </thead>
          <TableRows columns={columns} data={data} rowKey={rowKey} />
        </table>
      </div>

      {/* Mobile: cards empilhados */}
      <TableMobileCards columns={columns} data={data} rowKey={rowKey} />
    </>
  )
}
