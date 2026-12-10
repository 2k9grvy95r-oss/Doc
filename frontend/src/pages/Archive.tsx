import { useCallback, useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react'
import * as api from '../api'
import { errorText } from './util'

const PAGE = 50

const size = (n: number) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} kB`)
const when = (iso: string) => new Date(iso).toLocaleString('nl-BE', { dateStyle: 'short', timeStyle: 'short' })
const ICON: Record<string, string> = { foto: 'IMG', technische_fiche: 'TF', doc: 'DoC', cmr: 'CMR', zendnota: 'ZN', factuur: 'FACT', certificaat: 'CERT', ander: 'DOC' }

/** Lijst van koppelingen bewerken: soort + nummer (+ naam). */
function LinksEditor({ meta, links, onChange }: { meta: api.ArchiveMeta; links: api.ArchiveLink[]; onChange: (l: api.ArchiveLink[]) => void }) {
  const [kind, setKind] = useState(Object.keys(meta.link_kinds)[0])
  const [key, setKey] = useState('')
  const [label, setLabel] = useState('')
  function add() {
    if (!key.trim()) return
    onChange([...links.filter((l) => !(l.kind === kind && l.key === key.trim())), { kind, key: key.trim(), label: label.trim() }])
    setKey('')
    setLabel('')
  }
  return (
    <div className="stack small-gap">
      <div className="tags">
        {links.map((l) => (
          <span key={`${l.kind}:${l.key}`} className="tag">
            {meta.link_kinds[l.kind] ?? l.kind} {l.key}
            {l.label && ` · ${l.label}`}
            <button className="link small" onClick={() => onChange(links.filter((x) => x !== l))} title="Weghalen">
              ✕
            </button>
          </span>
        ))}
        {links.length === 0 && <span className="muted small">Nog niet gekoppeld</span>}
      </div>
      <div className="row tight">
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          {Object.entries(meta.link_kinds).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <input
          placeholder="Nummer"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              add()
            }
          }}
          style={{ width: 110 }}
        />
        <input placeholder="Naam (mag leeg)" value={label} onChange={(e) => setLabel(e.target.value)} style={{ width: 140 }} />
        <button type="button" className="secondary" onClick={add}>
          Koppelen
        </button>
      </div>
    </div>
  )
}

function UploadPanel({ meta, files, onDone, onCancel }: { meta: api.ArchiveMeta; files: File[]; onDone: () => void; onCancel: () => void }) {
  const guess = files.every((f) => /^image\//.test(f.type)) ? 'foto' : /cmr/i.test(files[0]?.name ?? '') ? 'cmr' : /zend/i.test(files[0]?.name ?? '') ? 'zendnota' : ''
  const [docType, setDocType] = useState(guess)
  const [department, setDepartment] = useState('')
  const [links, setLinks] = useState<api.ArchiveLink[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api.uploadArchive(files, docType, department, links)
      onDone()
    } catch (err) {
      setError(errorText(err, 'Opladen mislukt'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card stack upload-panel" onSubmit={submit}>
      <h3>
        {files.length} {files.length === 1 ? 'bestand' : 'bestanden'} opladen
      </h3>
      <div className="muted small">{files.map((f) => f.name).join(', ')}</div>
      <div className="row">
        <label>
          Soort
          <select value={docType} onChange={(e) => setDocType(e.target.value)} required>
            <option value="">Kies…</option>
            {Object.entries(meta.doc_types).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          Afdeling
          <select value={department} onChange={(e) => setDepartment(e.target.value)}>
            <option value="">–</option>
            {Object.entries(meta.departments).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div>
        <div className="small">Koppelen aan</div>
        <LinksEditor meta={meta} links={links} onChange={setLinks} />
      </div>
      {error && <p className="error">{error}</p>}
      <div className="buttons">
        <button disabled={busy || !docType}>{busy ? 'Bezig…' : 'Opladen'}</button>
        <button type="button" className="link" onClick={onCancel}>
          Annuleren
        </button>
      </div>
    </form>
  )
}

function DetailPanel({ meta, id, onChanged, onClose }: { meta: api.ArchiveMeta; id: number; onChanged: () => void; onClose: () => void }) {
  const [d, setD] = useState<api.ArchiveDetail | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [showLog, setShowLog] = useState(false)

  useEffect(() => {
    let url: string | null = null
    setPreview(null)
    api.getArchiveDoc(id).then(
      async (doc) => {
        setD(doc)
        const v = doc.latest
        if (v.media_type === 'application/pdf' || v.media_type.startsWith('image/')) {
          url = await api.archiveFileUrl(doc.id, v.id)
          setPreview(url)
        }
      },
      (err) => setError(errorText(err, 'Laden mislukt')),
    )
    return () => {
      if (url) URL.revokeObjectURL(url)
    }
  }, [id])

  async function run(action: () => Promise<api.ArchiveDetail>) {
    setError('')
    try {
      setD(await action())
      onChanged()
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  if (!d) return <aside className="card archive-detail">{error ? <p className="error">{error}</p> : 'Laden…'}</aside>
  const v = d.latest

  return (
    <aside className="card archive-detail stack">
      <div className="row spread">
        <input className="title-input" defaultValue={d.title} key={d.id} onBlur={(e) => e.target.value.trim() && e.target.value !== d.title && run(() => api.updateArchiveDoc(d.id, { title: e.target.value.trim() }))} />
        <button className="link" onClick={onClose}>
          ✕
        </button>
      </div>
      {preview && v.media_type.startsWith('image/') && <img src={preview} alt={d.title} className="archive-preview" />}
      {preview && v.media_type === 'application/pdf' && <iframe src={preview} title={d.title} className="archive-preview" />}
      {!preview && <div className="archive-preview empty muted small">Geen voorbeeld voor dit soort bestand. Download het om te openen.</div>}
      {error && <p className="error">{error}</p>}
      <dl>
        <dt>Soort</dt>
        <dd>
          <select value={d.doc_type} onChange={(e) => run(() => api.updateArchiveDoc(d.id, { doc_type: e.target.value }))}>
            {Object.entries(meta.doc_types).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </dd>
        <dt>Afdeling</dt>
        <dd>
          <select value={d.department} onChange={(e) => run(() => api.updateArchiveDoc(d.id, { department: e.target.value }))}>
            <option value="">–</option>
            {Object.entries(meta.departments).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </dd>
        <dt>Bestand</dt>
        <dd>
          {v.filename} · {size(v.size)} · versie {v.version}
          {!v.has_text && v.media_type === 'application/pdf' && <div className="muted small">Gescand: nog niet doorzoekbaar</div>}
        </dd>
        <dt>Opgeladen</dt>
        <dd>
          {d.created_by} · {when(d.created_at)}
        </dd>
        {d.source_path && (
          <>
            <dt>Kwam van</dt>
            <dd className="small">{d.source_path}</dd>
          </>
        )}
        <dt>Bewaren tot</dt>
        <dd>
          <input type="date" value={d.retention_until ?? ''} onChange={(e) => run(() => api.updateArchiveDoc(d.id, { retention_until: e.target.value || null }))} />
        </dd>
      </dl>
      <div>
        <div className="small">Gekoppeld aan</div>
        <LinksEditor meta={meta} links={d.links} onChange={(links) => run(() => api.setArchiveLinks(d.id, links))} />
      </div>
      <label>
        Opmerking
        <textarea defaultValue={d.note} key={`n${d.id}`} onBlur={(e) => e.target.value !== d.note && run(() => api.updateArchiveDoc(d.id, { note: e.target.value }))} />
      </label>
      <div className="buttons wrap">
        <button className="secondary" onClick={() => api.downloadArchiveFile(d.id, v).catch((err) => setError(errorText(err, 'Mislukt')))}>
          Downloaden
        </button>
        <label className="upload secondary-upload">
          Nieuwe versie
          <input
            type="file"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (file) run(() => api.newArchiveVersion(d.id, file))
            }}
          />
        </label>
        <button
          className="danger"
          onClick={async () => {
            if (!window.confirm(`"${d.title}" verwijderen uit het archief?`)) return
            await api.deleteArchiveDoc(d.id).catch((err) => setError(errorText(err, 'Mislukt')))
            onChanged()
            onClose()
          }}
        >
          Verwijderen
        </button>
      </div>
      {d.versions.length > 1 && (
        <div>
          <div className="small">Vorige versies</div>
          {d.versions.slice(1).map((x) => (
            <div key={x.id} className="small">
              <button className="link small" onClick={() => api.downloadArchiveFile(d.id, x)}>
                Versie {x.version}: {x.filename}
              </button>{' '}
              <span className="muted">
                {x.uploaded_by}, {when(x.created_at)}
              </span>
            </div>
          ))}
        </div>
      )}
      <button className="link small" onClick={() => setShowLog(!showLog)}>
        {showLog ? 'Logboek verbergen' : 'Logboek tonen'}
      </button>
      {showLog && (
        <table className="small">
          <tbody>
            {d.log.map((a, i) => (
              <tr key={i} className="static">
                <td className="nowrap">{when(a.at)}</td>
                <td>{a.user}</td>
                <td>
                  {a.action}
                  {a.detail && <span className="muted"> · {a.detail}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </aside>
  )
}

export default function Archive({ features, isAdmin }: { features: api.Features; isAdmin: boolean }) {
  const [meta, setMeta] = useState<api.ArchiveMeta | null>(null)
  const [filter, setFilter] = useState<api.ArchiveFilter>({})
  const [query, setQuery] = useState('')
  const [result, setResult] = useState<{ total: number; items: api.ArchiveDoc[] } | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [pending, setPending] = useState<File[] | null>(null)
  const [over, setOver] = useState(false)
  const [error, setError] = useState('')
  const picker = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api.archiveMeta().then(setMeta, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [])

  const load = useCallback(() => {
    api.searchArchive({ ...filter }).then(setResult, (err) => setError(errorText(err, 'Zoeken mislukt')))
  }, [filter])
  useEffect(load, [load])

  function set(patch: api.ArchiveFilter) {
    setFilter((f) => ({ ...f, ...patch, offset: 0 }))
  }

  function drop(e: DragEvent) {
    e.preventDefault()
    setOver(false)
    const files = Array.from(e.dataTransfer.files)
    if (files.length) setPending(files)
  }

  if (!meta) return <section className="card">{error ? <p className="error">{error}</p> : 'Laden…'}</section>
  // Enkel de eigen afdelingen kiezen bij opladen (de server controleert dat ook).
  const mine: api.ArchiveMeta = {
    ...meta,
    departments: Object.fromEntries(Object.entries(meta.departments).filter(([k]) => isAdmin || features[`afd_${k}`])),
  }
  const offset = filter.offset ?? 0

  return (
    <div className={`archive ${selected ? 'with-detail' : ''}`}>
      <div className="stack">
        <form
          className="search"
          onSubmit={(e) => {
            e.preventDefault()
            set({ q: query })
          }}
        >
          <input placeholder="Zoek in naam, inhoud, artikel, klant, order, zending…" value={query} onChange={(e) => setQuery(e.target.value)} />
          <button>Zoeken</button>
        </form>
        <div className="chips">
          <span className="muted small">Soort:</span>
          <button className={`chip ${!filter.doc_type ? 'on' : ''}`} onClick={() => set({ doc_type: '' })}>
            Alles
          </button>
          {Object.entries(meta.doc_types).map(([k, v]) => (
            <button key={k} className={`chip ${filter.doc_type === k ? 'on' : ''}`} onClick={() => set({ doc_type: k })}>
              {v}
            </button>
          ))}
        </div>
        <div className="row tight">
          <select value={filter.department ?? ''} onChange={(e) => set({ department: e.target.value })}>
            <option value="">Alle afdelingen</option>
            {Object.entries(meta.departments).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <select value={filter.kind ?? ''} onChange={(e) => set({ kind: e.target.value, key: '' })}>
            <option value="">Gekoppeld aan…</option>
            {Object.entries(meta.link_kinds).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          {filter.kind && <input placeholder="Nummer (leeg = alle)" defaultValue={filter.key} onBlur={(e) => set({ key: e.target.value.trim() })} style={{ width: 150 }} />}
        </div>
        <div
          className={`dropzone ${over ? 'over' : ''}`}
          onDragOver={(e) => {
            e.preventDefault()
            setOver(true)
          }}
          onDragLeave={() => setOver(false)}
          onDrop={drop}
        >
          Sleep bestanden hierheen (PDF, Word, Excel, foto's…) of{' '}
          <button className="link" onClick={() => picker.current?.click()}>
            kies bestanden
          </button>
          <input
            ref={picker}
            type="file"
            multiple
            hidden
            onChange={(e) => {
              const files = Array.from(e.target.files ?? [])
              e.target.value = ''
              if (files.length) setPending(files)
            }}
          />
        </div>
        {pending && (
          <UploadPanel
            meta={mine}
            files={pending}
            onCancel={() => setPending(null)}
            onDone={() => {
              setPending(null)
              load()
            }}
          />
        )}
        {error && <p className="error">{error}</p>}
        <section className="card flush">
          <table className="archive-list">
            <thead>
              <tr>
                <th />
                <th>Document</th>
                <th>Gekoppeld aan</th>
                <th>Afdeling</th>
                <th>Datum</th>
              </tr>
            </thead>
            <tbody>
              {result?.items.map((d) => (
                <tr key={d.id} className={selected === d.id ? 'active' : ''} onClick={() => setSelected(d.id)}>
                  <td>
                    <span className={`doc-icon ${d.doc_type}`}>{ICON[d.doc_type] ?? 'DOC'}</span>
                  </td>
                  <td>
                    {d.title}
                    <div className="muted small">
                      {meta.doc_types[d.doc_type]} · {d.latest.filename}
                      {d.latest.version > 1 && ` · versie ${d.latest.version}`}
                    </div>
                  </td>
                  <td>
                    <div className="tags">
                      {d.links.map((l) => (
                        <span key={`${l.kind}:${l.key}`} className="tag">
                          {meta.link_kinds[l.kind]} {l.key}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td>{meta.departments[d.department] ?? ''}</td>
                  <td className="nowrap muted small">{when(d.created_at)}</td>
                </tr>
              ))}
              {result && result.items.length === 0 && (
                <tr className="static">
                  <td colSpan={5} className="muted">
                    Niets gevonden.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
          {result && result.total > PAGE && (
            <div className="row spread pager">
              <span className="muted small">
                {offset + 1}–{Math.min(offset + PAGE, result.total)} van {result.total}
              </span>
              <span className="buttons">
                <button className="secondary" disabled={offset === 0} onClick={() => setFilter((f) => ({ ...f, offset: Math.max(0, offset - PAGE) }))}>
                  Vorige
                </button>
                <button className="secondary" disabled={offset + PAGE >= result.total} onClick={() => setFilter((f) => ({ ...f, offset: offset + PAGE }))}>
                  Volgende
                </button>
              </span>
            </div>
          )}
        </section>
      </div>
      {selected && <DetailPanel key={selected} meta={mine} id={selected} onChanged={load} onClose={() => setSelected(null)} />}
    </div>
  )
}
