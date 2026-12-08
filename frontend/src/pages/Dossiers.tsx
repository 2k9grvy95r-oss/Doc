import { useCallback, useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import Manual from './Manual'
import { errorText, formatDate, STATUS_LABEL, usePolling } from './util'

const CHECK_LABEL: Record<string, string> = {
  voldaan: 'Voldaan',
  voorwaardelijk: 'Voorwaardelijk',
  niet_voldaan: 'Niet voldaan',
  niet_van_toepassing: 'N.v.t.',
}
const CONFIDENCE_LABEL = { zeker: 'Zeker', twijfel: 'Twijfel', niet_gevonden: 'Niet gevonden' }

function SummaryBadges({ s }: { s: api.Summary }) {
  return (
    <span className="badges">
      <span className="badge voldaan">{s.checks.voldaan} voldaan</span>
      {s.checks.voorwaardelijk > 0 && <span className="badge voorwaardelijk">{s.checks.voorwaardelijk} voorwaardelijk</span>}
      {s.checks.niet_voldaan > 0 && <span className="badge niet_voldaan">{s.checks.niet_voldaan} niet voldaan</span>}
      {s.open_questions > 0 && <span className="badge vraag">{s.open_questions} vragen</span>}
    </span>
  )
}

function QuestionCard({ q, onAnswered }: { q: api.Question; onAnswered: () => void }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  async function answer(value: string) {
    if (!value.trim()) return
    try {
      await api.answerQuestion(q.id, value)
      onAnswered()
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }
  if (q.answer)
    return (
      <div className="question done">
        <div className="muted">{q.question}</div>
        <div>
          ✓ {q.answer} <span className="muted">({q.answered_by})</span>
        </div>
      </div>
    )
  return (
    <div className="question">
      <strong>{q.question}</strong>
      <div className="buttons wrap">
        {q.options.map((o) => (
          <button key={o} className="secondary" onClick={() => answer(o)}>
            {o}
          </button>
        ))}
      </div>
      <form
        className="search"
        onSubmit={(e) => {
          e.preventDefault()
          answer(text)
        }}
      >
        <input placeholder="Of typ een ander antwoord" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="secondary">Antwoorden</button>
      </form>
      {error && <p className="error">{error}</p>}
    </div>
  )
}

function FieldCell({ doc, f, lang, onSaved }: { doc: api.DocDetail; f: api.FieldValue; lang: api.Language; onSaved: (d: api.DocDetail) => void }) {
  const override = doc.overrides[f.key]?.[lang]
  const value = override ?? f[`value_${lang}`]
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(value)
  if (editing)
    return (
      <td>
        <textarea value={text} onChange={(e) => setText(e.target.value)} autoFocus />
        <div className="buttons">
          <button
            onClick={async () => {
              onSaved(await api.editField(doc.id, f.key, lang, text))
              setEditing(false)
            }}
          >
            Opslaan
          </button>
          <button className="link" onClick={() => setEditing(false)}>
            Annuleren
          </button>
        </div>
      </td>
    )
  return (
    <td className="editable" title="Klik om aan te passen" onClick={() => { setText(value); setEditing(true) }}>
      {value || <span className="muted">–</span>}
      {override !== undefined && <div className="muted">aangepast</div>}
    </td>
  )
}

function DocumentView({ docId, dossierId, items, onChanged }: { docId: number; dossierId: number; items: { item_num: string }[]; onChanged: () => void }) {
  const [doc, setDoc] = useState<api.DocDetail | null>(null)
  const [templates, setTemplates] = useState<api.TemplateSet[]>([])
  const [templateId, setTemplateId] = useState<number | null>(null)
  useEffect(() => {
    Promise.all([api.listTemplates(), api.getDossier(dossierId)]).then(([sets, dossier]) => {
      setTemplates(sets)
      const chosen = sets.find((t) => t.id === dossier.template_set_id) ?? sets.find((t) => t.is_default) ?? sets[0]
      setTemplateId(chosen?.id ?? null)
    }, () => setTemplates([]))
  }, [dossierId])
  function chooseTemplate(id: number) {
    setTemplateId(id)
    // Per dossier onthouden, zodat het de volgende keer al gekozen is.
    api.updateDossier(dossierId, { template_set_id: id }).catch((err) => setError(errorText(err, 'Opslaan mislukt')))
  }
  const [preview, setPreview] = useState<{ url: string; type: string } | null>(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    api.getDocument(docId).then(setDoc, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [docId])
  useEffect(load, [load])
  usePolling(!!doc && (doc.status === 'nieuw' || doc.status === 'bezig'), load)

  async function show(f: api.FileInfo) {
    setPreview({ url: await api.fileUrl(docId, f.id), type: f.media_type })
  }
  useEffect(() => {
    if (doc && !preview && doc.files[0]) show(doc.files[0])
  }, [doc?.id])

  if (!doc) return error ? <p className="error">{error}</p> : null
  const a = doc.analysis
  const reqName = (id: number) => doc.requirements[id] ?? `eis ${id}`

  async function generate(itemNum: string, lang: api.Language) {
    if (!doc) return
    const s = doc.summary
    if (!s.ready) {
      const lines = [
        s.checks.niet_voldaan ? `${s.checks.niet_voldaan} eisen niet voldaan` : '',
        s.checks.voorwaardelijk ? `${s.checks.voorwaardelijk} eisen voorwaardelijk` : '',
        s.open_questions ? `${s.open_questions} open vragen` : '',
        s.missing_fields.length ? `niet gevonden: ${s.missing_fields.join(', ')}` : '',
        doc.status !== 'klaar' ? 'de analyse is niet klaar' : '',
      ].filter(Boolean)
      if (!window.confirm(`Let op:\n- ${lines.join('\n- ')}\n\nToch een DoC maken?`)) return
    }
    try {
      await api.downloadDoc(itemNum, lang, doc.id, templateId)
    } catch (err) {
      setError(errorText(err, 'DoC maken mislukt'))
    }
  }

  return (
    <div className="compose">
      <section className="card preview">
        <div className="buttons wrap">
          {doc.files.map((f) => (
            <button key={f.id} className="secondary" onClick={() => show(f)}>
              {f.filename}
            </button>
          ))}
        </div>
        {preview &&
          (preview.type.startsWith('image/') ? (
            <img src={preview.url} alt="" />
          ) : preview.type === 'application/pdf' ? (
            <iframe src={preview.url} title="Leveranciers-DoC" />
          ) : (
            <p className="muted">
              Geen voorbeeld voor dit bestandstype. <a href={preview.url} download>Downloaden</a>
            </p>
          ))}
      </section>
      <section className="card">
        <h3>
          Versie {doc.version} {doc.current ? '' : '(verouderd)'} · {formatDate(doc.created_at)} · {doc.uploaded_by}
        </h3>
        <p>
          <strong>{STATUS_LABEL[doc.status]}</strong>
          {doc.error && <span className="error"> {doc.error}</span>}{' '}
          {(doc.status === 'klaar' || doc.status === 'fout' || doc.status === 'handmatig') && (
            <button className="link" onClick={() => api.reanalyze(doc.id).then(setDoc)}>
              Opnieuw analyseren
            </button>
          )}
        </p>
        {error && <p className="error">{error}</p>}
        {doc.status === 'handmatig' && (
          <Manual
            files={doc.files.map((f) => ({ name: f.filename, download: () => api.downloadDocFile(doc.id, f) }))}
            getPrompt={() => api.documentManualPrompt(doc.id)}
            submit={(text) => api.documentManualResult(doc.id, text)}
            onDone={setDoc}
          />
        )}
        {doc.questions.length > 0 && (
          <>
            <h3>Vragen bij twijfel</h3>
            {doc.questions.map((q) => (
              <QuestionCard key={q.id} q={q} onAnswered={load} />
            ))}
            {doc.questions.some((q) => q.answer) && doc.status === 'klaar' && (
              <p className="muted">
                Klaar met antwoorden? <button className="link" onClick={() => api.reanalyze(doc.id).then(setDoc)}>Opnieuw analyseren</button> met
                je antwoorden erbij.
              </p>
            )}
          </>
        )}
        {a && (
          <>
            <p className="muted">
              {a.document_title} · {a.supplier_name} · {a.document_date} · {a.products}
            </p>
            <SummaryBadges s={doc.summary} />
            <h3>DoC maken</h3>
            <label className="row">
              Sjabloon
              <select value={templateId ?? ''} onChange={(e) => chooseTemplate(Number(e.target.value))}>
                {templates.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                    {t.is_default ? ' (standaard)' : ''}
                    {t.files.length < 3 ? ' – nog niet in gebruik genomen' : ''}
                  </option>
                ))}
              </select>
            </label>
            <table>
              <tbody>
                {items.map((i) => (
                  <tr key={i.item_num} className="static">
                    <td>{i.item_num}</td>
                    <td className="buttons">
                      {api.LANGUAGES.map((lang) => (
                        <button key={lang} onClick={() => generate(i.item_num, lang)}>
                          {lang.toUpperCase()}
                        </button>
                      ))}
                    </td>
                  </tr>
                ))}
                {items.length === 0 && (
                  <tr className="static">
                    <td className="muted">Koppel eerst artikels aan dit dossier.</td>
                  </tr>
                )}
              </tbody>
            </table>
            <h3>Waarden voor de DoC</h3>
            <table className="fields">
              <thead>
                <tr>
                  <th>Veld</th>
                  <th>NL</th>
                  <th>FR</th>
                  <th>EN</th>
                </tr>
              </thead>
              <tbody>
                {a.fields.map((f) => (
                  <tr key={f.key} className="static">
                    <td>
                      {doc.field_help[f.key] ?? f.key}
                      <div className={`badge ${f.confidence}`}>{CONFIDENCE_LABEL[f.confidence]}</div>
                      {f.source && <div className="muted small">{f.source}</div>}
                    </td>
                    {api.LANGUAGES.map((lang) => (
                      <FieldCell key={lang} doc={doc} f={f} lang={lang} onSaved={setDoc} />
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Wetgeving volgens de leverancier</h3>
            <ul>
              {a.legal_references.map((r) => (
                <li key={r.reference}>
                  <strong>{r.reference}</strong> {r.description_nl}
                </li>
              ))}
            </ul>
            <h3>Toetsing aan de regelgeving</h3>
            <table>
              <tbody>
                {a.checks.map((c) => (
                  <tr key={c.requirement_id} className="static">
                    <td className="nowrap">
                      <span className={`badge ${c.status}`}>{CHECK_LABEL[c.status] ?? c.status}</span>
                    </td>
                    <td>
                      <span className="muted">{reqName(c.requirement_id)}</span> {c.explanation}
                      {c.source && <div className="muted small">{c.source}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        <button className="link" onClick={onChanged}>
          Terug naar het dossier
        </button>
      </section>
    </div>
  )
}

function ItemPicker({ d, onSaved, onClose }: { d: api.DossierDetail; onSaved: (d: api.DossierDetail) => void; onClose: () => void }) {
  const [items, setItems] = useState<api.SupplierItem[] | null>(null)
  const [checked, setChecked] = useState<Set<string>>(new Set())
  const [filter, setFilter] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.supplierItems(d.id).then(
      (list) => {
        setItems(list)
        const current = new Set(d.items.map((i) => i.item_num))
        // Eerste keer: alles aanvinken wat nog in geen ander dossier van deze leverancier zit.
        setChecked(current.size ? current : new Set(list.filter((i) => i.dossiers.length === 0).map((i) => i.item_num)))
      },
      (err) => setError(errorText(err, 'Ophalen uit het ERP mislukt')),
    )
  }, [d.id, d.items])

  const q = filter.trim().toUpperCase()
  const visible = (items ?? []).filter(
    (i) => !q || [i.item_num, i.description, i.supplier_item_num, i.supplier_description, ...i.groups].some((x) => x.toUpperCase().includes(q)),
  )
  const toggle = (num: string, on: boolean) =>
    setChecked((prev) => {
      const next = new Set(prev)
      if (on) next.add(num)
      else next.delete(num)
      return next
    })

  async function save() {
    setBusy(true)
    setError('')
    try {
      onSaved(await api.setItems(d.id, [...checked]))
      onClose()
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="picker">
      <h3>Artikels van {d.supplier_name} uit het ERP</h3>
      {error && <p className="error">{error}</p>}
      {!items && !error && <p className="muted">Ophalen uit het ERP…</p>}
      {items && (
        <>
          <div className="search">
            <input placeholder="Filter op nummer, omschrijving of groep" value={filter} onChange={(e) => setFilter(e.target.value)} />
            <button className="secondary" onClick={() => visible.forEach((i) => toggle(i.item_num, true))}>
              Alles aan
            </button>
            <button className="secondary" onClick={() => visible.forEach((i) => toggle(i.item_num, false))}>
              Alles uit
            </button>
          </div>
          <p className="muted">
            {checked.size} van {items.length} artikels aangevinkt
          </p>
          <div className="picker-list">
            <table>
              <tbody>
                {visible.map((i) => (
                  <tr key={i.item_num} onClick={() => toggle(i.item_num, !checked.has(i.item_num))}>
                    <td>
                      <input type="checkbox" checked={checked.has(i.item_num)} readOnly />
                    </td>
                    <td className="nowrap">{i.item_num}</td>
                    <td>
                      {i.description}
                      <div className="muted small">
                        {[i.supplier_item_num, i.supplier_description].filter(Boolean).join(' · ')}
                        {i.dossiers.length > 0 && <span className="badge twijfel">ook in: {i.dossiers.join(', ')}</span>}
                      </div>
                    </td>
                    <td className="muted small">{i.groups.filter(Boolean).join(' / ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="buttons">
            <button onClick={save} disabled={busy}>
              {busy ? 'Bezig…' : 'Opslaan'}
            </button>
            <button className="link" onClick={onClose}>
              Annuleren
            </button>
          </div>
        </>
      )}
    </div>
  )
}

function DossierView({ id, onChanged, onOpenDoc }: { id: number; onChanged: () => void; onOpenDoc: (docId: number, items: { item_num: string }[]) => void }) {
  const [d, setD] = useState<api.DossierDetail | null>(null)
  const setDocId = (docId: number) => d && onOpenDoc(docId, d.items)
  const [item, setItem] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const [picking, setPicking] = useState(false)
  const load = useCallback(() => {
    api.getDossier(id).then(setD, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [id])
  useEffect(load, [load])
  usePolling(!!d && d.documents.some((x) => x.status === 'nieuw' || x.status === 'bezig'), load)

  async function run<T>(fn: () => Promise<T>, after?: (r: T) => void) {
    setError('')
    setBusy(true)
    try {
      const r = await fn()
      after?.(r)
    } catch (err) {
      setError(errorText(err, 'Mislukt'))
    } finally {
      setBusy(false)
    }
  }

  function upload(files: File[]) {
    if (files.length)
      run(() => api.uploadDocuments(id, files), (doc) => {
        onChanged()
        setDocId(doc.id)
      })
  }

  if (!d) return error ? <p className="error">{error}</p> : null

  return (
    <section className="card">
      <h2>
        {d.supplier_name} · {d.name}
      </h2>
      {error && <p className="error">{error}</p>}
      <div
        className={`dropzone ${drag ? 'over' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          upload(Array.from(e.dataTransfer.files))
        }}
      >
        <p>
          Sleep hier de DoC van de leverancier en de bijlagen naartoe (PDF, Word, Excel, afbeeldingen), of{' '}
          <label className="link inline">
            kies bestanden
            <input type="file" multiple hidden accept=".pdf,.docx,.xlsx,.png,.jpg,.jpeg" onChange={(e) => upload(Array.from(e.target.files ?? []))} />
          </label>
          . Dat wordt een nieuwe versie; de AI leest ze meteen.
        </p>
        {busy && <p className="muted">Bezig met opladen…</p>}
      </div>
      <h3>Versies</h3>
      <table>
        <tbody>
          {d.documents.map((doc) => (
            <tr key={doc.id} onClick={() => setDocId(doc.id)}>
              <td className="nowrap">
                v{doc.version} {doc.current ? <span className="badge voldaan">Actueel</span> : <span className="badge state">Verouderd</span>}
              </td>
              <td>
                {doc.files.map((f) => f.filename).join(', ')}
                <div className="muted">
                  {formatDate(doc.created_at)} · {doc.uploaded_by}
                </div>
              </td>
              <td className="nowrap">{STATUS_LABEL[doc.status]}</td>
            </tr>
          ))}
          {d.documents.length === 0 && (
            <tr className="static">
              <td className="muted">Nog geen documenten.</td>
            </tr>
          )}
        </tbody>
      </table>
      <h3>Artikels van ACE in dit dossier</h3>
      {d.supplier_num &&
        (picking ? (
          <ItemPicker d={d} onSaved={(r) => { setD(r); onChanged() }} onClose={() => setPicking(false)} />
        ) : (
          <p>
            <button onClick={() => setPicking(true)}>Artikels van de leverancier kiezen</button>
          </p>
        ))}
      <form className="search" onSubmit={(e: FormEvent) => { e.preventDefault(); run(() => api.addItem(id, item), (r) => { setD(r); setItem(''); onChanged() }) }}>
        <input placeholder="Of voeg een artikelnummer toe" value={item} onChange={(e) => setItem(e.target.value)} />
        <button disabled={busy || !item.trim()}>Toevoegen</button>
      </form>
      <table>
        <tbody>
          {d.items.map((i) => (
            <tr key={i.item_num} className="static">
              <td>{i.item_num}</td>
              <td>{i.description}</td>
              <td>
                <button className="link" onClick={() => run(() => api.removeItem(id, i.item_num), (r) => { setD(r); onChanged() })}>
                  Verwijderen
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        <button className="link" onClick={() => run(() => api.updateDossier(id, { archived: !d.archived }), (r) => { setD(r); onChanged() })}>
          {d.archived ? 'Terugzetten uit archief' : 'Dossier archiveren'}
        </button>
      </p>
    </section>
  )
}

export default function Dossiers() {
  const [list, setList] = useState<api.Dossier[]>([])
  const [archived, setArchived] = useState(false)
  const [selected, setSelected] = useState<number | null>(null)
  const [openDoc, setOpenDoc] = useState<{ id: number; items: { item_num: string }[] } | null>(null)
  const [supplier, setSupplier] = useState<api.SupplierSummary | null>(null)
  const [supplierQuery, setSupplierQuery] = useState('')
  const [supplierHits, setSupplierHits] = useState<api.SupplierSummary[]>([])
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const load = useCallback(() => {
    api.listDossiers(archived).then(setList, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [archived])
  useEffect(load, [load])

  async function create(e: FormEvent) {
    e.preventDefault()
    try {
      if (!supplier) return
      const d = await api.createDossier(supplier.name, supplier.supplier_num, name)
      setSupplier(null)
      setSupplierQuery('')
      setSupplierHits([])
      setName('')
      load()
      setSelected(d.id)
    } catch (err) {
      setError(errorText(err, 'Aanmaken mislukt'))
    }
  }

  if (openDoc)
    return (
      <DocumentView
        docId={openDoc.id}
        dossierId={selected ?? 0}
        items={openDoc.items}
        onChanged={() => {
          setOpenDoc(null)
          load()
        }}
      />
    )

  const bySupplier = list.reduce<Record<string, api.Dossier[]>>((acc, d) => {
    ;(acc[d.supplier_name] ??= []).push(d)
    return acc
  }, {})

  return (
    <div className="columns wide-right">
      <div className="stack">
        <section className="card">
          <h2>Leveranciers en dossiers</h2>
          <label className="check">
            <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Archief tonen
          </label>
          {error && <p className="error">{error}</p>}
          <table>
            <tbody>
              {Object.entries(bySupplier).map(([s, ds]) => [
                <tr key={s} className="static group">
                  <td colSpan={2}>{s}</td>
                </tr>,
                ...ds.map((d) => (
                  <tr key={d.id} className={selected === d.id ? 'active' : ''} onClick={() => setSelected(d.id)}>
                    <td>
                      {d.name}
                      <div className="muted">
                        {d.item_count} artikels{d.latest ? ` · v${d.latest.version} · ${STATUS_LABEL[d.latest.status]}` : ' · geen DoC'}
                      </div>
                    </td>
                    <td>{d.summary && d.latest?.status === 'klaar' && <SummaryBadges s={d.summary} />}</td>
                  </tr>
                )),
              ])}
              {list.length === 0 && (
                <tr className="static">
                  <td className="muted">Nog geen dossiers.</td>
                </tr>
              )}
            </tbody>
          </table>
        </section>
        <form className="card stack" onSubmit={create}>
          <h3>Nieuw dossier</h3>
          {supplier ? (
            <p>
              Leverancier: <strong>{supplier.name}</strong> ({supplier.supplier_num}){' '}
              <button type="button" className="link" onClick={() => setSupplier(null)}>
                wijzigen
              </button>
            </p>
          ) : (
            <>
              <label>
                Leverancier (uit het ERP)
                <div className="search">
                  <input value={supplierQuery} onChange={(e) => setSupplierQuery(e.target.value)} placeholder="Naam of nummer" />
                  <button
                    type="button"
                    className="secondary"
                    onClick={() =>
                      api.searchSuppliers(supplierQuery).then(setSupplierHits, (err) => setError(errorText(err, 'Zoeken mislukt')))
                    }
                  >
                    Zoeken
                  </button>
                </div>
              </label>
              {supplierHits.length > 0 && (
                <table>
                  <tbody>
                    {supplierHits.map((s) => (
                      <tr key={s.supplier_num} onClick={() => setSupplier(s)}>
                        <td>{s.supplier_num}</td>
                        <td>
                          {s.name} {s.blocked && <span className="badge niet_voldaan">geblokkeerd</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </>
          )}
          <label>
            Naam van het dossier
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="bv. PP schalen" required />
          </label>
          <button disabled={!supplier}>Aanmaken</button>
        </form>
      </div>
      {selected && (
        <DossierView key={selected} id={selected} onChanged={load} onOpenDoc={(id, items) => setOpenDoc({ id, items })} />
      )}
    </div>
  )
}
