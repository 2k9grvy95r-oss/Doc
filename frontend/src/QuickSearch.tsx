import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import * as api from './api'
import Icon, { type IconName } from './Icon'
import { go } from './nav'

/** Een pagina uit het menu, om er via snelzoeken naartoe te springen. */
export type MenuTarget = { label: string; group: string; icon: IconName; path: string }

type Row = { key: string; title: string; sub: string; icon: IconName; path: string }

const ICON: Record<api.SearchKind, IconName> = { artikel: 'archief', document: 'archief', factuur: 'facturen', dossier: 'dossiers' }

function pathFor(kind: api.SearchKind, id: string | number, features: api.Features): string {
  const enc = encodeURIComponent(String(id))
  if (kind === 'artikel') return `/archief/artikel/${enc}`
  if (kind === 'document') return `/archief/document/${enc}`
  if (kind === 'dossier') return `/dossiers/${enc}`
  return features.facturen ? `/facturen/goedkeuren/${enc}` : `/facturen/inboeken/${enc}`
}

/** Snelzoeken: Ctrl+K (of /) opent een zoekveld over pagina's, artikels, documenten, facturen en dossiers. */
export default function QuickSearch({ pages, features, onClose }: { pages: MenuTarget[]; features: api.Features; onClose: () => void }) {
  const [q, setQ] = useState('')
  const [result, setResult] = useState<api.SearchResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [active, setActive] = useState(0)
  const dialog = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const d = dialog.current
    if (d && !d.open) d.showModal()
  }, [])

  useEffect(() => {
    setResult(null)
    setError('')
    setActive(0)
    if (q.trim().length < 2) return
    const ctrl = new AbortController()
    const t = window.setTimeout(() => {
      setBusy(true)
      api
        .quickSearch(q.trim(), ctrl.signal)
        .then(setResult, (err) => {
          if (!ctrl.signal.aborted) setError(err instanceof Error ? err.message : 'Zoeken mislukt')
        })
        .finally(() => setBusy(false))
    }, 250)
    return () => {
      ctrl.abort()
      window.clearTimeout(t)
    }
  }, [q])

  const sections = useMemo(() => {
    const needle = q.trim().toLowerCase()
    const out: { label: string; rows: Row[] }[] = []
    const menu = pages.filter((p) => !needle || p.label.toLowerCase().includes(needle) || p.group.toLowerCase().includes(needle))
    if (menu.length) out.push({ label: 'Pagina’s', rows: menu.map((p) => ({ key: `p${p.path}`, title: p.label, sub: p.group, icon: p.icon, path: p.path })) })
    for (const g of result?.groups ?? []) {
      out.push({
        label: g.label,
        rows: g.items.map((x) => ({ key: `${g.kind}${x.id}`, title: x.title, sub: x.sub, icon: ICON[g.kind], path: pathFor(g.kind, x.id, features) })),
      })
    }
    if (needle.length >= 2 && features.archief)
      out.push({ label: 'Verder zoeken', rows: [{ key: 'archief', title: `Zoek “${q.trim()}” in het archief`, sub: 'Alle documenten en artikels', icon: 'zoeken', path: `/archief?q=${encodeURIComponent(q.trim())}` }] })
    return out
  }, [q, result, pages, features])
  const rows = sections.flatMap((s) => s.rows)

  function open(row: Row | undefined) {
    if (!row) return
    onClose()
    go(row.path)
  }

  function onKey(e: KeyboardEvent) {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((a) => Math.min(a + 1, rows.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((a) => Math.max(a - 1, 0))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      open(rows[active])
    }
  }

  let i = -1
  return (
    <dialog
      ref={dialog}
      className="qs"
      aria-label="Snelzoeken"
      onClose={onClose}
      onClick={(e) => {
        if (e.target === dialog.current) dialog.current?.close()
      }}
    >
      <div className="qs-input">
        <Icon name="zoeken" />
        <input autoFocus placeholder="Zoek een pagina, artikel, document, factuur of dossier…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} aria-label="Zoekterm" />
        <kbd>Esc</kbd>
      </div>
      <div className="qs-results" role="listbox" aria-label="Resultaten">
        {sections.map((s) => (
          <div key={s.label}>
            <div className="qs-group">{s.label}</div>
            {s.rows.map((r) => {
              i += 1
              const idx = i
              return (
                <button key={r.key} role="option" aria-selected={idx === active} className={idx === active ? 'active' : ''} onMouseMove={() => setActive(idx)} onClick={() => open(r)}>
                  <Icon name={r.icon} />
                  <span className="qs-title">{r.title}</span>
                  <span className="muted small">{r.sub}</span>
                </button>
              )
            })}
          </div>
        ))}
        {busy && <p className="muted small qs-note">Zoeken…</p>}
        {error && <p className="error qs-note">{error}</p>}
        {result?.warnings.map((w) => (
          <p key={w} className="muted small qs-note">
            {w}
          </p>
        ))}
        {!busy && result && q.trim().length >= 2 && result.groups.length === 0 && <p className="muted small qs-note">Niets gevonden in artikels, documenten, facturen of dossiers.</p>}
      </div>
      <div className="qs-foot muted small">
        <span>
          <kbd>↑</kbd> <kbd>↓</kbd> kiezen
        </span>
        <span>
          <kbd>Enter</kbd> openen
        </span>
      </div>
    </dialog>
  )
}
