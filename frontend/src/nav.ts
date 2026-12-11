import { useCallback, useSyncExternalStore } from 'react'

/**
 * Eenvoudige navigatie met echte adressen (/facturen/goedkeuren/12): de terugknop werkt,
 * F5 houdt je op dezelfde plek en je kan een link doorsturen. De server geeft voor elk
 * adres dat niet met /api begint index.html terug.
 */

const listeners = new Set<() => void>()
const notify = () => listeners.forEach((f) => f())
window.addEventListener('popstate', notify)

function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

const snapshot = () => window.location.pathname + window.location.search

/** Naar een ander adres gaan. Met replace komt er geen extra stap in de terugknop. */
export function go(path: string, replace = false) {
  if (path === snapshot()) return
  window.history[replace ? 'replaceState' : 'pushState'](null, '', path)
  window.scrollTo(0, 0)
  notify()
}

export function segmentsOf(path: string): string[] {
  return path
    .split('?')[0]
    .split('/')
    .filter(Boolean)
    .map((s) => decodeURIComponent(s))
}

/** Het huidige adres, opgesplitst: /facturen/goedkeuren/12 → ['facturen', 'goedkeuren', '12']. */
export function usePath(): string[] {
  return segmentsOf(useSyncExternalStore(subscribe, snapshot))
}

export function useQueryParam(name: string): string {
  useSyncExternalStore(subscribe, snapshot)
  return new URLSearchParams(window.location.search).get(name) ?? ''
}

/**
 * Een deel van het adres als toestand van een scherm. Index 1 is het eerste deel na de pagina
 * (bv. het tabblad), index 2 het deel daarna (bv. het nummer van de geopende factuur).
 * Wijzigen schrapt alles wat erna kwam. null = dit deel weglaten.
 */
export function useSegment(index: number): [string, (value: string | number | null, replace?: boolean) => void] {
  const path = usePath()
  const value = path[index] ?? ''
  const set = useCallback(
    (v: string | number | null, replace = false) => {
      const current = segmentsOf(snapshot())
      const next = current.slice(0, index)
      while (next.length < index) next.push('-')
      if (v !== null && v !== '') next.push(String(v))
      go('/' + next.map(encodeURIComponent).join('/'), replace)
    },
    [index],
  )
  return [value, set]
}

/** Zoals useSegment, maar als getal (null als er geen geldig nummer staat). */
export function useIdSegment(index: number): [number | null, (id: number | null, replace?: boolean) => void] {
  const [raw, set] = useSegment(index)
  const n = Number(raw)
  return [raw && Number.isInteger(n) && n > 0 ? n : null, set]
}
