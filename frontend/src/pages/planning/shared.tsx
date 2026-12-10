import { useEffect, useState } from 'react'

export const fmtNum = (n: number | null | undefined, digits = 0) =>
  n == null ? '' : n.toLocaleString('nl-BE', { maximumFractionDigits: digits })
export const fmtDate = (d: string | null | undefined) =>
  d ? new Date(d.length === 10 ? d + 'T00:00' : d).toLocaleDateString('nl-BE', { day: '2-digit', month: '2-digit' }) : ''
export const fmtDateTime = (d: string | null | undefined) =>
  d ? new Date(d).toLocaleString('nl-BE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : ''
export const today = () => new Date().toISOString().slice(0, 10)

/** Getal invullen; "1.000" en "1000" werken allebei. Bewaart bij verlaten van het veld. */
export function NumField({ value, onSave, width = 90, placeholder }: { value: number | null; onSave: (v: number | null) => void; width?: number; placeholder?: string }) {
  const [text, setText] = useState(fmtNum(value, 2))
  useEffect(() => setText(fmtNum(value, 2)), [value])
  function commit() {
    const clean = text.replace(/\s|\./g, '').replace(',', '.')
    const v = clean === '' ? null : Number(clean)
    if (v !== null && Number.isNaN(v)) {
      setText(fmtNum(value, 2))
      return
    }
    if (v !== value) onSave(v)
  }
  return (
    <input
      className="cell-input num"
      style={{ width }}
      value={text}
      placeholder={placeholder}
      inputMode="decimal"
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
    />
  )
}

export function TextField({ value, onSave, width = 160, placeholder }: { value: string; onSave: (v: string) => void; width?: number; placeholder?: string }) {
  const [text, setText] = useState(value)
  useEffect(() => setText(value), [value])
  return (
    <input
      className="cell-input"
      style={{ width }}
      value={text}
      placeholder={placeholder}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => text.trim() !== value && onSave(text.trim())}
      onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
    />
  )
}

export function DateField({ value, onSave }: { value: string | null; onSave: (v: string | null) => void }) {
  return <input className="cell-input" type="date" value={value ?? ''} onChange={(e) => onSave(e.target.value || null)} />
}
