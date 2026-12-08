import { useEffect } from 'react'

export const errorText = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback)

export const STATUS_LABEL: Record<string, string> = {
  nieuw: 'In de wachtrij',
  bezig: 'AI is aan het lezen…',
  klaar: 'Klaar',
  fout: 'Fout',
  handmatig: 'Wacht op Claude Desktop',
}

/** Herlaadt zolang de AI nog bezig is (elke 5 seconden). */
export function usePolling(active: boolean, reload: () => void) {
  useEffect(() => {
    if (!active) return
    const t = setInterval(reload, 5000)
    return () => clearInterval(t)
  }, [active, reload])
}

export const formatDate = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString('nl-BE') : '–')
