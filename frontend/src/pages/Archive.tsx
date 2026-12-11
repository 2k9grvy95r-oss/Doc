import { useCallback, useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react'
import * as api from '../api'
import { go, useQueryParam, useSegment } from '../nav'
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

/** Eerste submap onder de gekozen map (bv. "Klanten/1200/CMR.pdf" -> "1200"), of '' voor losse bestanden. */
const subfolder = (f: File) => {
  const parts = (f.webkitRelativePath || '').split('/')
  return parts.length > 2 ? parts[1] : ''
}

/** Waar het nummer voor de koppeling vandaan komt: "naam:artikel" of "map:klant"; '' = niet koppelen. */
function LinkFromSelect({ meta, value, onChange, folder }: { meta: api.ArchiveMeta; value: string; onChange: (v: string) => void; folder: boolean }) {
  return (
    <label>
      Automatisch koppelen
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">niet</option>
        {Object.entries(meta.link_kinds).map(([k, v]) => (
          <option key={`naam:${k}`} value={`naam:${k}`}>
            bestandsnaam = {v.toLowerCase()}nummer
          </option>
        ))}
        {folder &&
          Object.entries(meta.link_kinds).map(([k, v]) => (
            <option key={`map:${k}`} value={`map:${k}`}>
              naam van de submap = {v.toLowerCase()}nummer
            </option>
          ))}
      </select>
    </label>
  )
}

/** Namen zonder gekend nummer: de gebruiker vult het juiste nummer in (voorstel staat al ingevuld) of laat leeg. */
function UnknownNames({ names, keys, onChange }: { names: string[]; keys: Record<string, string>; onChange: (k: Record<string, string>) => void }) {
  return (
    <table className="small">
      <tbody>
        {names.slice(0, 200).map((n) => (
          <tr key={n} className="static">
            <td>{n}</td>
            <td>
              <input
                placeholder="leeg = niet koppelen"
                value={keys[n] ?? ''}
                onChange={(e) => onChange({ ...keys, [n]: e.target.value })}
                style={{ width: 150 }}
              />
            </td>
          </tr>
        ))}
        {names.length > 200 && (
          <tr className="static">
            <td colSpan={2} className="muted">
              en nog {names.length - 200} (die worden niet gekoppeld)
            </td>
          </tr>
        )}
      </tbody>
    </table>
  )
}

function UploadPanel({ meta, files, folder, onDone, onCancel }: { meta: api.ArchiveMeta; files: File[]; folder: boolean; onDone: () => void; onCancel: () => void }) {
  const guess = files.every((f) => /^image\//.test(f.type)) ? 'foto' : /cmr/i.test(files[0]?.name ?? '') ? 'cmr' : /zend/i.test(files[0]?.name ?? '') ? 'zendnota' : ''
  const [docType, setDocType] = useState(guess)
  const [department, setDepartment] = useState('')
  const [links, setLinks] = useState<api.ArchiveLink[]>([])
  const [linkFrom, setLinkFrom] = useState('')
  const [unknown, setUnknown] = useState<string[] | null>(null)
  const [nameKeys, setNameKeys] = useState<Record<string, string>>({})
  const [existing, setExisting] = useState<Record<string, api.SameName[]> | null>(null)
  const [versionOf, setVersionOf] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const subs = new Set(files.map(subfolder).filter(Boolean))
  const [from, linkKind] = linkFrom ? linkFrom.split(':') : ['', '']

  async function submit(e: FormEvent) {
    e.preventDefault()
    await proceed()
  }

  /** Stap voor stap: eerst vragen bij namen die al in het archief staan, dan bij onbekende artikelnummers, dan opladen. */
  async function proceed() {
    setError('')
    try {
      if (existing === null) {
        const found = await api.sameName(files.map((f) => f.name))
        setExisting(found)
        if (Object.keys(found).length) {
          setVersionOf(Object.fromEntries(Object.entries(found).map(([n, hits]) => [n, String(hits[0].id)])))
          return
        }
      }
      const rest = files.filter((f) => !versionOf[f.name])
      if (from === 'naam' && unknown === null && rest.length) {
        const m = await api.matchNames(linkKind, rest.map((f) => f.name))
        const missing = rest.map((f) => f.name).filter((n) => !m.keys[n])
        if (m.checked && missing.length) {
          setNameKeys(Object.fromEntries(missing.map((n) => [n, m.suggestions[n] ?? ''])))
          setUnknown(missing)
          return
        }
      }
      await upload(rest)
    } catch (err) {
      setError(errorText(err, 'Controle van de namen mislukt'))
    }
  }

  async function upload(rest: File[]) {
    let done = 0
    try {
      // Nieuwe versies van bestaande documenten (een identiek bestand wordt geen nieuwe versie).
      for (const f of files.filter((x) => versionOf[x.name])) {
        setBusy(`Bezig… ${done} van ${files.length}`)
        await api.newArchiveVersion(Number(versionOf[f.name]), f)
        done += 1
      }
      // De rest per submap opladen (elk met zijn eigen koppeling), in stukken van 50 bestanden.
      const groups = new Map<string, File[]>()
      rest.forEach((f) => {
        const k = from === 'map' ? subfolder(f) : ''
        groups.set(k, [...(groups.get(k) ?? []), f])
      })
      for (const [sub, group] of groups) {
        const own = sub ? [...links.filter((l) => !(l.kind === linkKind && l.key === sub)), { kind: linkKind, key: sub.slice(0, 100), label: '' }] : links
        for (let i = 0; i < group.length; i += 50) {
          setBusy(`Bezig… ${done} van ${files.length}`)
          await api.uploadArchive(group.slice(i, i + 50), docType, department, own, from === 'naam' ? linkKind : '', nameKeys)
          done += Math.min(50, group.length - i)
        }
      }
      onDone()
    } catch (err) {
      setError(`${errorText(err, 'Opladen mislukt')}${done ? ` (${done} van ${files.length} bestanden waren al opgeladen)` : ''}`)
    } finally {
      setBusy('')
    }
  }

  const sameNames = existing ? Object.keys(existing) : []

  return (
    <form className="card stack upload-panel" onSubmit={submit}>
      <h3>
        {files.length} {files.length === 1 ? 'bestand' : 'bestanden'} opladen
        {folder && subs.size > 0 && ` uit ${subs.size} submappen`}
      </h3>
      <div className="muted small">
        {files.slice(0, 20).map((f) => f.webkitRelativePath || f.name).join(', ')}
        {files.length > 20 && ` en nog ${files.length - 20}`}
      </div>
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
        <LinkFromSelect
          meta={meta}
          value={linkFrom}
          folder={folder && subs.size > 0}
          onChange={(v) => {
            setLinkFrom(v)
            setUnknown(null)
          }}
        />
      </div>
      <div>
        <div className="small">{folder ? 'Alle bestanden ook koppelen aan' : 'Koppelen aan'}</div>
        <LinksEditor meta={meta} links={links} onChange={setLinks} />
      </div>
      {error && <p className="error">{error}</p>}
      {sameNames.length > 0 && existing && (
        <div className="card stack question">
          <strong>
            {sameNames.length === 1 ? 'Er staat al een document' : `Er staan al ${sameNames.length} documenten`} met dezelfde bestandsnaam in het archief
          </strong>
          <span className="small">Kies per bestand: een nieuwe versie van dat document (de vorige versie blijft bewaard) of een apart document. Een identiek bestand wordt geen nieuwe versie.</span>
          <table className="small">
            <tbody>
              {sameNames.slice(0, 200).map((n) => (
                <tr key={n} className="static">
                  <td>{n}</td>
                  <td>
                    <select value={versionOf[n] ?? ''} onChange={(e) => setVersionOf({ ...versionOf, [n]: e.target.value })}>
                      {existing[n].map((h) => (
                        <option key={h.id} value={String(h.id)}>
                          nieuwe versie van "{h.title}" (nu versie {h.version}
                          {h.links.length ? `, ${h.links.slice(0, 2).join(', ')}` : ''})
                        </option>
                      ))}
                      <option value="">apart document</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {unknown && (
        <div className="card stack question">
          <strong>
            {unknown.length} van de {files.length} bestandsnamen {unknown.length === 1 ? 'is' : 'zijn'} geen gekend {meta.link_kinds[linkKind]?.toLowerCase()}nummer
          </strong>
          <span className="small">Vul het juiste nummer in (een voorstel staat al ingevuld) of laat het leeg: dan komt het bestand zonder koppeling in het archief. De andere bestanden worden gewoon gekoppeld.</span>
          <UnknownNames names={unknown} keys={nameKeys} onChange={setNameKeys} />
          <div className="buttons">
            <button type="button" disabled={!!busy} onClick={() => proceed()}>
              {busy || 'Opladen'}
            </button>
            <button type="button" className="link" onClick={() => setUnknown(null)} disabled={!!busy}>
              Terug
            </button>
          </div>
        </div>
      )}
      <div className="buttons">
        <button disabled={!!busy || !docType || !!unknown}>{busy || (existing === null ? 'Opladen' : 'Verder')}</button>
        <button type="button" className="link" onClick={onCancel} disabled={!!busy}>
          Annuleren
        </button>
      </div>
    </form>
  )
}

/** Netwerkmap die de server zelf leest (enkel beheerders). Eerst een proef, dan echt. */
function ServerFolderImport({ meta, onDone }: { meta: api.ArchiveMeta; onDone: () => void }) {
  const [folder, setFolder] = useState('')
  const [docType, setDocType] = useState('')
  const [department, setDepartment] = useState('')
  const [linkFrom, setLinkFrom] = useState('')
  const [nameKeys, setNameKeys] = useState<Record<string, string>>({})
  const [state, setState] = useState<api.FolderImport | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.folderImportStatus().then(setState, () => setState(null))
  }, [])
  useEffect(() => {
    if (!state?.running) return
    const t = window.setTimeout(() => api.folderImportStatus().then((s) => {
      setState(s)
      if (!s.running && !s.dry_run) onDone()
    }, () => undefined), 1500)
    return () => window.clearTimeout(t)
  }, [state, onDone])

  const base = (path: string) => path.split(/[\\/]/).pop() ?? path
  useEffect(() => {
    // Na een proef: de voorstellen klaarzetten als antwoord op de vraag.
    if (state && !state.running && state.dry_run) setNameKeys(Object.fromEntries(state.unlinked.map((u) => [base(u.file), u.suggestion ?? ''])))
  }, [state])

  async function start(dry_run: boolean) {
    setError('')
    try {
      const [from, kind] = linkFrom ? linkFrom.split(':') : ['map', '']
      setState(await api.startFolderImport({ folder, doc_type: docType, department, link_kind: kind, link_from: from, name_keys: dry_run ? {} : nameKeys, dry_run }))
    } catch (err) {
      setError(errorText(err, 'Starten mislukt'))
    }
  }

  const sameAsProof = state && !state.running && state.dry_run && !state.failed && state.folder === folder.trim().replace(/^"|"$/g, '')
  return (
    <div className="stack">
      <p className="muted small">
        De server leest de map zelf en zet alle bestanden (ook in submappen) over. De map blijft ongewijzigd. Opnieuw starten is veilig: wat al
        overgezet is, wordt overgeslagen; gewijzigde bestanden worden een nieuwe versie.
      </p>
      <label>
        Map
        <input placeholder="\\server\share\CMR" value={folder} onChange={(e) => setFolder(e.target.value)} />
      </label>
      <div className="row">
        <label>
          Soort
          <select value={docType} onChange={(e) => setDocType(e.target.value)}>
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
        <LinkFromSelect meta={meta} value={linkFrom} onChange={setLinkFrom} folder />
      </div>
      {error && <p className="error">{error}</p>}
      <div className="buttons">
        <button className="secondary" disabled={!folder.trim() || !docType || !!state?.running} onClick={() => start(true)}>
          Proef (enkel tellen)
        </button>
        <button disabled={!folder.trim() || !docType || !!state?.running || !sameAsProof} onClick={() => start(false)} title={sameAsProof ? '' : 'Doe eerst een proef met deze map'}>
          Overzetten
        </button>
      </div>
      {state && state.started_at && (
        <div className="card stack small">
          <strong>
            {state.dry_run ? 'Proef' : 'Overzetting'} van {state.folder} ({state.started_by})
          </strong>
          {state.running && <span>{state.progress}</span>}
          {state.failed && <p className="error">{state.failed}</p>}
          {!state.running && !state.failed && (
            <span>
              {state.dry_run ? 'Zou nieuw zijn' : 'Nieuw'}: {state.new} · {state.dry_run ? 'zou een nieuwe versie zijn' : 'nieuwe versies'}: {state.versions} · al
              overgezet: {state.unchanged} · overgeslagen: {state.skipped.length} · fouten: {state.errors.length}
            </span>
          )}
          {!state.running && state.unlinked.length > 0 && (
            <div className="question">
              <strong>
                {state.unlinked.length} {state.unlinked.length === 1 ? 'bestandsnaam is' : 'bestandsnamen zijn'} geen gekend artikelnummer
              </strong>
              {state.dry_run ? (
                <>
                  <span>Vul het juiste nummer in (een voorstel staat al ingevuld) of laat het leeg: dan komt het bestand zonder koppeling in het archief. Daarna Overzetten.</span>
                  <UnknownNames names={state.unlinked.map((u) => base(u.file))} keys={nameKeys} onChange={setNameKeys} />
                </>
              ) : (
                <div className="muted">
                  Die bestanden staan in het archief zonder koppeling; zoek ze op naam en koppel ze zelf.{' '}
                  {state.unlinked.slice(0, 30).map((u) => base(u.file)).join(', ')}
                  {state.unlinked.length > 30 && ` en nog ${state.unlinked.length - 30}`}
                </div>
              )}
            </div>
          )}
          {[...state.errors.map((x) => `Fout: ${x}`), ...state.skipped.map((x) => `Overgeslagen: ${x}`)].slice(0, 50).map((x) => (
            <div key={x} className="muted">
              {x}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

type ImportMode = 'bestanden' | 'map' | 'server'

function ImportDialog({ meta, isAdmin, onDone, onClose }: { meta: api.ArchiveMeta; isAdmin: boolean; onDone: () => void; onClose: () => void }) {
  const [mode, setMode] = useState<ImportMode>('bestanden')
  const [files, setFiles] = useState<File[] | null>(null)
  const [over, setOver] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const folderPicker = useRef<HTMLInputElement>(null)
  useEffect(() => {
    // Een map kiezen in de browser kan enkel met dit (niet-standaard) attribuut.
    folderPicker.current?.setAttribute('webkitdirectory', '')
  }, [mode])

  const options: [ImportMode, string, string][] = [
    ['bestanden', 'Bestanden', 'Een of meer bestanden van je pc'],
    ['map', 'Map van je pc', 'Een hele map met submappen, bv. een map per klant'],
    ...(isAdmin ? [['server', 'Netwerkmap', 'Een map op de netwerkshare, door de server overgezet'] as [ImportMode, string, string]] : []),
  ]
  const pick = (list: FileList | null) => {
    const chosen = Array.from(list ?? [])
    if (chosen.length) setFiles(chosen)
  }

  return (
    <div className="modal-back" onClick={onClose}>
      <div className="card modal stack" onClick={(e) => e.stopPropagation()}>
        <div className="row spread">
          <h2>Importeren in het archief</h2>
          <button className="link" onClick={onClose}>
            ✕
          </button>
        </div>
        <div className="import-options">
          {options.map(([k, label, hint]) => (
            <button
              key={k}
              className={`import-option ${mode === k ? 'on' : ''}`}
              onClick={() => {
                setMode(k)
                setFiles(null)
              }}
            >
              <strong>{label}</strong>
              <span className="muted small">{hint}</span>
            </button>
          ))}
        </div>
        {mode === 'server' && <ServerFolderImport meta={meta} onDone={onDone} />}
        {mode !== 'server' && !files && (
          <div
            className={`dropzone ${over ? 'over' : ''}`}
            onDragOver={(e) => {
              e.preventDefault()
              setOver(true)
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(e: DragEvent) => {
              e.preventDefault()
              setOver(false)
              pick(e.dataTransfer.files)
            }}
          >
            {mode === 'bestanden' ? (
              <>
                Sleep bestanden hierheen (PDF, Word, Excel, foto's…) of{' '}
                <button className="link" onClick={() => picker.current?.click()}>
                  kies bestanden
                </button>
              </>
            ) : (
              <button className="secondary" onClick={() => folderPicker.current?.click()}>
                Kies een map
              </button>
            )}
            <input ref={picker} type="file" multiple hidden onChange={(e) => (pick(e.target.files), (e.target.value = ''))} />
            <input ref={folderPicker} type="file" multiple hidden onChange={(e) => (pick(e.target.files), (e.target.value = ''))} />
          </div>
        )}
        {mode !== 'server' && files && (
          <UploadPanel
            meta={meta}
            files={files}
            folder={mode === 'map'}
            onCancel={() => setFiles(null)}
            onDone={() => {
              setFiles(null)
              onDone()
              onClose()
            }}
          />
        )}
      </div>
    </div>
  )
}

/** Artikel uit het ERP met zijn documenten in het archief (vroeger het tabblad Artikels). */
function ArticlePanel({ meta, itemNum, onOpenDoc, onClose }: { meta: api.ArchiveMeta; itemNum: string; onOpenDoc: (id: number) => void; onClose: () => void }) {
  const [a, setA] = useState<api.ArticleDetail | null>(null)
  const [docs, setDocs] = useState<api.ArchiveDoc[] | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api.getArticle(itemNum).then(setA, (err) => setError(errorText(err, 'Artikel laden mislukt')))
    api.searchArchive({ kind: 'artikel', key: itemNum }).then((r) => setDocs(r.items), () => setDocs([]))
  }, [itemNum])

  return (
    <aside className="card archive-detail stack">
      <div className="row spread">
        <h2>Artikel {itemNum}</h2>
        <button className="link" onClick={onClose}>
          ✕
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {!a && !error && <p className="muted">Laden…</p>}
      {a && (
        <>
          <div>
            {a.description}
            {a.description2 && <div className="muted small">{a.description2}</div>}
          </div>
          <dl>
            <dt>Groepen</dt>
            <dd>{a.groups.filter(Boolean).join(' / ') || '–'}</dd>
            <dt>Eenheid</dt>
            <dd>{a.stock_unit || '–'}</dd>
            <dt>Gewicht</dt>
            <dd>{a.weight ?? '–'}</dd>
            <dt>Land van oorsprong</dt>
            <dd>{a.origin_country || '–'}</dd>
            <dt>EAN</dt>
            <dd>{a.ean_codes.join(', ') || '–'}</dd>
            <dt>Verpakking</dt>
            <dd>{a.packaging ? `${a.packaging.quantity ?? '?'} ${a.stock_unit} / ${a.packaging.unit}` : '–'}</dd>
          </dl>
        </>
      )}
      <div>
        <div className="small">Documenten in het archief</div>
        {docs === null && <span className="muted small">Laden…</span>}
        {docs?.length === 0 && <span className="muted small">Nog geen documenten gekoppeld aan dit artikel.</span>}
        {docs?.map((d) => (
          <div key={d.id}>
            <button className="link" onClick={() => onOpenDoc(d.id)}>
              <span className={`doc-icon ${d.doc_type}`}>{ICON[d.doc_type] ?? 'DOC'}</span> {d.title}
            </button>{' '}
            <span className="muted small">{meta.doc_types[d.doc_type]}</span>
          </div>
        ))}
      </div>
      {a && (
        <>
          <div>
            <div className="small">DoC in Word</div>
            <div className="buttons">
              {api.LANGUAGES.map((lang) => (
                <button key={lang} className="secondary" onClick={() => api.downloadProductfiche(a.item_num, lang).catch((err) => setError(errorText(err, 'Maken mislukt')))}>
                  {lang.toUpperCase()}
                </button>
              ))}
            </div>
          </div>
          {a.specifications.length > 0 && (
            <div>
              <div className="small">Specificaties</div>
              <table className="small">
                <tbody>
                  {a.specifications.map((x) => (
                    <tr key={x.spec_id} className="static">
                      <td>{x.name || x.spec_id}</td>
                      <td>{x.value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </aside>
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

type Selected = { doc: number } | { article: string } | null

export default function Archive({ features, isAdmin }: { features: api.Features; isAdmin: boolean }) {
  const [meta, setMeta] = useState<api.ArchiveMeta | null>(null)
  // De zoekterm staat in het adres (?q=…), zodat F5 en de terugknop de zoekopdracht bewaren.
  const urlQ = useQueryParam('q')
  const [filter, setFilter] = useState<api.ArchiveFilter>(urlQ ? { q: urlQ } : {})
  const [query, setQuery] = useState(urlQ)
  const [result, setResult] = useState<{ total: number; items: api.ArchiveDoc[] } | null>(null)
  const [articles, setArticles] = useState<api.ArticleSummary[] | null>(null)
  const [articleError, setArticleError] = useState('')
  const [selKind] = useSegment(1)
  const [selKey] = useSegment(2)
  const selected: Selected = selKind === 'document' && Number(selKey) > 0 ? { doc: Number(selKey) } : selKind === 'artikel' && selKey ? { article: selKey } : null
  const setSelected = useCallback((s: Selected) => {
    const base = s === null ? '/archief' : 'doc' in s ? `/archief/document/${s.doc}` : `/archief/artikel/${encodeURIComponent(s.article)}`
    go(base + window.location.search)
  }, [])
  const [importing, setImporting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.archiveMeta().then(setMeta, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [])

  // Niets tonen zolang er niet gezocht of gefilterd is.
  const searching = !!(filter.q || filter.doc_type || filter.department || filter.kind)
  const load = useCallback(() => {
    if (!searching) {
      setResult(null)
      return
    }
    api.searchArchive({ ...filter }).then(setResult, (err) => setError(errorText(err, 'Zoeken mislukt')))
  }, [filter, searching])
  useEffect(load, [load])

  useEffect(() => {
    setArticles(null)
    setArticleError('')
    if (!filter.q) return
    api.searchArticles(filter.q).then(setArticles, (err) => setArticleError(errorText(err, 'Artikels zoeken mislukt')))
  }, [filter.q])

  // Een zoekterm van buitenaf (snelzoeken: "Zoek in het archief") overnemen.
  useEffect(() => {
    setQuery(urlQ)
    setFilter((f) => ((f.q ?? '') === urlQ ? f : { ...f, q: urlQ, offset: 0 }))
  }, [urlQ])

  function set(patch: api.ArchiveFilter) {
    setFilter((f) => ({ ...f, ...patch, offset: 0 }))
    if (patch.q !== undefined) {
      const params = new URLSearchParams(window.location.search)
      if (patch.q) params.set('q', patch.q)
      else params.delete('q')
      const qs = params.toString()
      go(window.location.pathname + (qs ? `?${qs}` : ''), true)
    }
  }

  if (!meta) return <section className="card">{error ? <p className="error">{error}</p> : 'Laden…'}</section>
  // Enkel de eigen afdelingen kiezen bij opladen (de server controleert dat ook).
  const mine: api.ArchiveMeta = {
    ...meta,
    departments: Object.fromEntries(Object.entries(meta.departments).filter(([k]) => isAdmin || features[`afd_${k}`])),
  }
  const offset = filter.offset ?? 0
  const selDoc = selected && 'doc' in selected ? selected.doc : null
  const selArticle = selected && 'article' in selected ? selected.article : null

  return (
    <div className={`archive ${selected ? 'with-detail' : ''}`}>
      <div className="stack">
        <div className="row tight">
          <form
            className="search grow"
            onSubmit={(e) => {
              e.preventDefault()
              set({ q: query.trim() })
            }}
          >
            <input autoFocus placeholder="Zoek een artikel of document: nummer, naam, inhoud, klant, order, zending…" value={query} onChange={(e) => setQuery(e.target.value)} />
            <button>Zoeken</button>
          </form>
          <button className="secondary" onClick={() => setImporting(true)}>
            Importeren…
          </button>
        </div>
        <div className="chips">
          <span className="muted small">Soort:</span>
          <button className={`chip ${!filter.doc_type ? 'on' : ''}`} onClick={() => set({ doc_type: '' })}>
            Alles
          </button>
          {Object.entries(meta.doc_types).map(([k, v]) => (
            <button key={k} className={`chip ${filter.doc_type === k ? 'on' : ''}`} onClick={() => set({ doc_type: filter.doc_type === k ? '' : k })}>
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
          {searching && (
            <button
              className="link small"
              onClick={() => {
                setQuery('')
                setFilter({})
                go('/archief', true)
              }}
            >
              Wissen
            </button>
          )}
        </div>
        {error && <p className="error">{error}</p>}
        {!searching && <p className="muted">Zoek een artikel of document, of kies een soort of afdeling om te beginnen.</p>}
        {filter.q && (articles?.length || articleError) ? (
          <section className="card flush">
            <table className="archive-list">
              <thead>
                <tr>
                  <th />
                  <th>Artikel</th>
                  <th>Omschrijving</th>
                </tr>
              </thead>
              <tbody>
                {articleError && (
                  <tr className="static">
                    <td colSpan={3} className="error">
                      {articleError}
                    </td>
                  </tr>
                )}
                {articles?.map((x) => (
                  <tr key={x.item_num} className={selArticle === x.item_num ? 'active' : ''} onClick={() => setSelected({ article: x.item_num })}>
                    <td>
                      <span className="doc-icon artikel">ART</span>
                    </td>
                    <td className="nowrap">{x.item_num}</td>
                    <td>
                      {x.description}
                      {x.groups.filter(Boolean).length > 0 && <div className="muted small">{x.groups.filter(Boolean).join(' / ')}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ) : null}
        {searching && (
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
                  <tr key={d.id} className={selDoc === d.id ? 'active' : ''} onClick={() => setSelected({ doc: d.id })}>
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
                {!result && (
                  <tr className="static">
                    <td colSpan={5} className="muted">
                      Zoeken…
                    </td>
                  </tr>
                )}
                {result && result.items.length === 0 && (
                  <tr className="static">
                    <td colSpan={5} className="muted">
                      Geen documenten gevonden.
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
        )}
      </div>
      {selDoc !== null && <DetailPanel key={selDoc} meta={mine} id={selDoc} onChanged={load} onClose={() => setSelected(null)} />}
      {selArticle !== null && <ArticlePanel key={selArticle} meta={meta} itemNum={selArticle} onOpenDoc={(id) => setSelected({ doc: id })} onClose={() => setSelected(null)} />}
      {importing && <ImportDialog meta={mine} isAdmin={isAdmin} onDone={load} onClose={() => setImporting(false)} />}
    </div>
  )
}
