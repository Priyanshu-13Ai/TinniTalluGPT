import { ReactNode, useState, useEffect, useCallback, useRef } from 'react'

const STORAGE_KEY = 'tinnitallugpt_sidebar_width'
const DEFAULT_WIDTH = 252
const MIN_WIDTH = 240
const MAX_WIDTH = 420

interface Props {
  isOpen: boolean
  minWidth?: number
  maxWidth?: number
  defaultWidth?: number
  children: ReactNode
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}

function getSavedWidth(min: number, max: number, fallback: number): number {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return fallback
    const parsed = Number(raw)
    if (Number.isFinite(parsed)) {
      return clamp(parsed, min, max)
    }
  } catch {
    // ignore storage errors
  }
  return fallback
}

export function ResizableSidebar({
  isOpen,
  minWidth = MIN_WIDTH,
  maxWidth = MAX_WIDTH,
  defaultWidth = DEFAULT_WIDTH,
  children,
}: Props) {
  const [sidebarWidth, setSidebarWidth] = useState<number>(() =>
    getSavedWidth(minWidth, maxWidth, defaultWidth),
  )
  const [isResizing, setIsResizing] = useState(false)
  const latestWidthRef = useRef(sidebarWidth)
  latestWidthRef.current = sidebarWidth

  const persistWidth = useCallback((width: number) => {
    try {
      localStorage.setItem(STORAGE_KEY, String(width))
    } catch {
      // ignore storage errors
    }
  }, [])

  const handlePointerDown = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    // Only primary mouse button / touch / pen
    if (e.button !== 0 && e.pointerType === 'mouse') return
    if (window.innerWidth <= 768) return
    e.preventDefault()
    setIsResizing(true)
  }, [])

  const handleDoubleClick = useCallback(() => {
    if (window.innerWidth <= 768) return
    const reset = clamp(defaultWidth, minWidth, maxWidth)
    setSidebarWidth(reset)
    persistWidth(reset)
  }, [defaultWidth, minWidth, maxWidth, persistWidth])

  useEffect(() => {
    if (!isResizing) return

    const prevUserSelect = document.body.style.userSelect
    const prevCursor = document.body.style.cursor
    document.body.style.userSelect = 'none'
    document.body.style.cursor = 'col-resize'

    const handlePointerMove = (e: PointerEvent) => {
      const nextWidth = clamp(Math.round(e.clientX), minWidth, maxWidth)
      setSidebarWidth(nextWidth)
    }

    const stopResizing = () => {
      setIsResizing(false)
      persistWidth(latestWidthRef.current)
    }

    window.addEventListener('pointermove', handlePointerMove)
    window.addEventListener('pointerup', stopResizing)
    window.addEventListener('pointercancel', stopResizing)

    return () => {
      document.body.style.userSelect = prevUserSelect
      document.body.style.cursor = prevCursor
      window.removeEventListener('pointermove', handlePointerMove)
      window.removeEventListener('pointerup', stopResizing)
      window.removeEventListener('pointercancel', stopResizing)
    }
  }, [isResizing, minWidth, maxWidth, persistWidth])

  return (
    <aside
      className={`sidebar ${isOpen ? 'open' : 'collapsed'} ${isResizing ? 'resizing' : ''}`}
      style={{ width: isOpen ? `${sidebarWidth}px` : '0px' }}
    >
      {children}
      {isOpen && (
        <div
          className="sidebar-resize-handle"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize sidebar"
          aria-valuenow={sidebarWidth}
          aria-valuemin={minWidth}
          aria-valuemax={maxWidth}
          onPointerDown={handlePointerDown}
          onDoubleClick={handleDoubleClick}
        />
      )}
    </aside>
  )
}
