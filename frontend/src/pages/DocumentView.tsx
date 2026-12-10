import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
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
const BLOCK_COLORS = ['#8250df', '#0969da', '#bf3989', '#1a7f37', '#bc4c00', '#6e7781']
const LANG_NAME: Record<api.Language, string> = { nl: 'NL', fr: 'FR', en: 'EN' }

type Step = 'docs' | 'vragen' | 'blokken' | 'waarden' | 'maken'

export function SummaryBadges({ s }: { s: api.Summary }) {
  return (
    <span className="badges">
      <span className="badge voldaan">{s.checks.voldaan} voldaan</span>
      {s.checks.voorwaardelijk > 0 && <span className="badge voorwaardelijk">{s.checks.voorwaardelijk} voorwaardelijk</span>}
      {s.checks.niet_voldaan > 0 && <span className="badge niet_voldaan">{s.checks.niet_voldaan} niet voldaan</span>}
      {s.open_questions > 0 && <span className="badge vraag">{s.open_questions} vragen</span>}
    </span>
  )
}

function firstStep(doc: api.DocDetail): Step {
  if (doc.status !== 'klaar') return 'docs'
  if (doc.questions.some((q) => !q.answer)) return 'vragen'
  return 'maken'
}

export default function DocumentView({
  docId,
  dossierId,
  items,
  onChanged,
}: {
  docId: number
  dossierId: number
  items: { item_num: string }[]
  onChanged: () => void
}) {
  const [doc, setDoc] = useState<api.DocDetail | null>(null)
  const [step, setStep] = useState<Step | null>(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    api.getDocument(docId).then(setDoc, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [docId])
  useEffect(load, [load])
  usePolling(!!doc && (doc.status === 'nieuw' || doc.status === 'bezig'), load)
  useEffect(() => {
    if (doc && step === null) setStep(firstStep(doc))
  }, [doc, step])

  if (!doc || !step) return error ? <p className="error">{error}</p> : null
  const open = doc.questions.filter((q) => !q.answer).length
  const canReanalyze = doc.status === 'klaar' || doc.status === 'fout' || doc.status === 'handmatig'
  const steps: { key: Step; label: string; done: boolean }[] = [
    { key: 'docs', label: '1 Documenten', done: doc.status === 'klaar' },
    { key: 'vragen', label: open ? `2 Vragen (${open})` : '2 Vragen', done: doc.status === 'klaar' && open === 0 },
    { key: 'blokken', label: doc.blocks.length ? `3 Blokken (${doc.blocks.length})` : '3 Blokken aanduiden', done: doc.blocks.length > 0 },
    { key: 'waarden', label: '4 Waarden en toetsing', done: false },
    { key: 'maken', label: '5 DoC maken', done: false },
  ]

  return (
    <div className="docview">
      <div className="card docview-head">
        <div className="grow">
          <button className="link" onClick={onChanged}>
            ‹ Terug naar het dossier
          </button>
          <h2>
            Versie {doc.version} {doc.current ? '' : '(verouderd)'} · {formatDate(doc.created_at)} · {doc.uploaded_by}
          </h2>
          {doc.analysis && (
            <div className="muted small">
              {doc.analysis.document_title} · {doc.analysis.supplier_name} · {doc.analysis.document_date}
            </div>
          )}
        </div>
        <div className="docview-status">
          <strong>{STATUS_LABEL[doc.status]}</strong>
          {doc.analysis && <SummaryBadges s={doc.summary} />}
          {canReanalyze && (
            <button className="secondary" onClick={() => api.reanalyze(doc.id).then(setDoc, (e) => setError(errorText(e, 'Mislukt')))}>
              Opnieuw analyseren
            </button>
          )}
        </div>
      </div>
      <nav className="steps" aria-label="Stappen">
        {steps.map((s) => (
          <button key={s.key} className={`step ${step === s.key ? 'on' : ''} ${s.done ? 'done' : ''}`} aria-current={step === s.key ? 'step' : undefined} onClick={() => setStep(s.key)}>
            {s.done && step !== s.key ? '✓ ' : ''}
            {s.label}
          </button>
        ))}
      </nav>
      {doc.error && <p className="error">{doc.error}</p>}
      {error && <p className="error">{error}</p>}
      {step === 'blokken' ? (
        <BlocksStep doc={doc} onDoc={setDoc} onError={setError} />
      ) : step === 'vragen' ? (
        <QuestionsStep doc={doc} onDoc={setDoc} reload={load} next={() => setStep('blokken')} />
      ) : (
        <div className="compose">
          <FilePreview doc={doc} />
          <section className="card stack">
            {step === 'docs' && <DocsStep doc={doc} onDoc={setDoc} next={() => setStep(firstStep(doc) === 'docs' ? 'docs' : 'vragen')} />}
            {step === 'waarden' && <ValuesStep doc={doc} onDoc={setDoc} />}
            {step === 'maken' && <MakeStep doc={doc} dossierId={dossierId} items={items} onError={setError} />}
          </section>
        </div>
      )}
    </div>
  )
}

function FilePreview({ doc }: { doc: api.DocDetail }) {
  const [preview, setPreview] = useState<{ id: number; url: string; type: string } | null>(null)
  async function show(f: api.FileInfo) {
    setPreview({ id: f.id, url: await api.fileUrl(doc.id, f.id), type: f.media_type })
  }
  useEffect(() => {
    if (doc.files[0]) show(doc.files[0])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc.id])
  return (
    <section className="card preview">
      <div className="buttons wrap">
        {doc.files.map((f) => (
          <button key={f.id} className={preview?.id === f.id ? '' : 'secondary'} onClick={() => show(f)}>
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
  )
}

// ---------- Stap 1: documenten ----------

function DocsStep({ doc, onDoc, next }: { doc: api.DocDetail; onDoc: (d: api.DocDetail) => void; next: () => void }) {
  const a = doc.analysis
  return (
    <>
      <h3>Documenten</h3>
      <ul>
        {doc.files.map((f, i) => (
          <li key={f.id}>
            {f.filename} <span className="muted">{i === 0 ? '(de DoC)' : '(bijlage)'}</span>
          </li>
        ))}
      </ul>
      {(doc.status === 'nieuw' || doc.status === 'bezig') && <p className="muted">De AI leest de documenten. Dit kan enkele minuten duren.</p>}
      {doc.status === 'handmatig' && (
        <Manual
          files={doc.files.map((f) => ({ name: f.filename, download: () => api.downloadDocFile(doc.id, f) }))}
          getPrompt={() => api.documentManualPrompt(doc.id)}
          submit={(text) => api.documentManualResult(doc.id, text)}
          onDone={onDoc}
        />
      )}
      {a && (
        <>
          <p>
            <strong>{a.document_title}</strong>
            <br />
            {a.supplier_name} · {a.document_date}
            <br />
            <span className="muted">{a.products}</span>
          </p>
          <div className="buttons">
            <button onClick={next}>Volgende stap</button>
          </div>
        </>
      )}
    </>
  )
}

// ---------- Stap 2: vragen, één per keer ----------

function QuestionsStep({ doc, onDoc, reload, next }: { doc: api.DocDetail; onDoc: (d: api.DocDetail) => void; reload: () => void; next: () => void }) {
  const open = doc.questions.filter((q) => !q.answer)
  const answered = doc.questions.filter((q) => q.answer)
  const [index, setIndex] = useState(0)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [showDone, setShowDone] = useState(false)
  const i = Math.min(index, Math.max(0, open.length - 1))
  const q = open[i]

  async function answer(value: string) {
    if (!q || !value.trim()) return
    setError('')
    try {
      await api.answerQuestion(q.id, value)
      setText('')
      reload()
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  return (
    <div className="compose">
      {q?.has_location ? <QuestionPlace doc={doc} q={q} /> : <FilePreview doc={doc} />}
      <section className="card stack">
      {q ? (
        <>
          <div className="row">
            <button className="secondary square" aria-label="Vorige vraag" disabled={i === 0} onClick={() => setIndex(i - 1)}>
              ‹
            </button>
            <strong>
              Vraag {i + 1} van {open.length}
            </strong>
            <button className="secondary square" aria-label="Volgende vraag" disabled={i >= open.length - 1} onClick={() => setIndex(i + 1)}>
              ›
            </button>
          </div>
          <div className="question">
            {q.topic && <div className="muted small">{q.topic}</div>}
            <p className="big">{q.question}</p>
            <div className="stack">
              {q.options.map((o) => (
                <button key={o} className="secondary option" onClick={() => answer(o)}>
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
        </>
      ) : (
        <>
          <h3>{doc.questions.length ? 'Alle vragen zijn beantwoord' : 'Geen vragen bij twijfel'}</h3>
          {answered.length > 0 && doc.status === 'klaar' && (
            <p>
              <button onClick={() => api.reanalyze(doc.id).then(onDoc)}>Opnieuw analyseren met je antwoorden erbij</button>
            </p>
          )}
          <div className="buttons">
            <button className="secondary" onClick={next}>
              Volgende stap: blokken aanduiden
            </button>
          </div>
        </>
      )}
      {answered.length > 0 && (
        <div>
          <button className="link" onClick={() => setShowDone(!showDone)}>
            {showDone ? '▾' : '▸'} {answered.length} beantwoorde {answered.length === 1 ? 'vraag' : 'vragen'}
          </button>
          {showDone &&
            answered.map((a) => (
              <div key={a.id} className="question done">
                <div className="muted">{a.question}</div>
                <div>
                  ✓ {a.answer} <span className="muted">({a.answered_by})</span>
                </div>
              </div>
            ))}
        </div>
      )}
      </section>
    </div>
  )
}

/** De pagina waarover de vraag gaat, met het stuk geel aangeduid. */
function QuestionPlace({ doc, q }: { doc: api.DocDetail; q: api.Question }) {
  const [loc, setLoc] = useState<api.Location | null>(null)
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    let gone = false
    setLoc(null)
    setUrl(null)
    api.questionLocation(q.id).then(async (l) => {
      if (gone) return
      setLoc(l)
      if (l.file_id !== null) {
        const u = await api.pageUrl(doc.id, l.file_id, l.page)
        if (!gone) setUrl(u)
      }
    }, () => !gone && setLoc({ file_id: null, page: 0, boxes: [] }))
    return () => {
      gone = true
    }
  }, [doc.id, q.id])
  if (loc && loc.file_id === null) return <FilePreview doc={doc} />
  const file = doc.files.find((f) => f.id === loc?.file_id)
  return (
    <section className="card preview">
      <div className="muted small">
        {file ? `${file.filename} · pagina ${loc!.page + 1}` : 'Plaats in het document zoeken…'}
        {loc && file && loc.boxes.length === 0 && ' · de passage zelf kon niet aangeduid worden (gescand document?)'}
      </div>
      <div className="marker readonly">
        {url ? <img src={url} alt={`Pagina ${loc!.page + 1}`} /> : <div className="marker-loading muted">Pagina laden…</div>}
        {url &&
          loc?.boxes.map((b, i) => (
            <div key={i} className="hl" style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` }} />
          ))}
      </div>
    </section>
  )
}

// ---------- Stap 3: blokken aanduiden ----------

type Box = { x: number; y: number; w: number; h: number }

function BlocksStep({ doc, onDoc, onError }: { doc: api.DocDetail; onDoc: (d: api.DocDetail) => void; onError: (e: string) => void }) {
  const [pages, setPages] = useState<Record<number, number>>({})
  const [fileId, setFileId] = useState<number | null>(null)
  const [page, setPage] = useState(0)
  const [url, setUrl] = useState<string | null>(null)
  const [draft, setDraft] = useState<Box | null>(null)
  const [drawing, setDrawing] = useState<{ x0: number; y0: number } | null>(null)
  const [selected, setSelected] = useState<number | null>(null)
  const [slots, setSlots] = useState<string[]>([])
  const area = useRef<HTMLDivElement>(null)

  useEffect(() => {
    Promise.all(doc.files.map((f) => api.filePages(doc.id, f.id).then((r) => [f.id, r.pages] as const, () => [f.id, 0] as const))).then((list) => {
      const map = Object.fromEntries(list)
      setPages(map)
      setFileId((cur) => cur ?? list.find(([, n]) => n > 0)?.[0] ?? null)
    })
    api.blockSlots().then(setSlots, () => setSlots([]))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc.id])

  useEffect(() => {
    if (fileId === null) return
    let gone = false
    setUrl(null)
    api.pageUrl(doc.id, fileId, page).then((u) => !gone && setUrl(u), (err) => onError(errorText(err, 'Pagina tonen mislukt')))
    return () => {
      gone = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc.id, fileId, page])

  const markable = doc.files.filter((f) => (pages[f.id] ?? 0) > 0)
  const count = fileId !== null ? pages[fileId] ?? 0 : 0
  const colorOf = (id: number) => BLOCK_COLORS[doc.blocks.findIndex((b) => b.id === id) % BLOCK_COLORS.length]

  function point(e: ReactPointerEvent) {
    const r = area.current!.getBoundingClientRect()
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) }
  }
  function down(e: ReactPointerEvent) {
    if (e.button !== 0) return
    const p = point(e)
    ;(e.target as Element).setPointerCapture?.(e.pointerId)
    setDrawing({ x0: p.x, y0: p.y })
    setDraft({ x: p.x, y: p.y, w: 0, h: 0 })
    setSelected(null)
  }
  function move(e: ReactPointerEvent) {
    if (!drawing) return
    const p = point(e)
    setDraft({ x: Math.min(p.x, drawing.x0), y: Math.min(p.y, drawing.y0), w: Math.abs(p.x - drawing.x0), h: Math.abs(p.y - drawing.y0) })
  }
  function up() {
    setDrawing(null)
    if (draft && (draft.w < 0.02 || draft.h < 0.01)) setDraft(null)
  }

  async function save(slot: string, mode: 'text' | 'image') {
    if (!draft || fileId === null) return
    try {
      const d = await api.createBlock(doc.id, { file_id: fileId, page, ...draft }, slot, mode)
      onDoc(d)
      setDraft(null)
      setSelected(d.blocks[d.blocks.length - 1]?.id ?? null)
      if (!slots.includes(slot)) setSlots([...slots, slot].sort())
    } catch (err) {
      onError(errorText(err, 'Blok bewaren mislukt'))
    }
  }

  const here = doc.blocks.filter((b) => b.file_id === fileId && b.page === page)
  return (
    <div className="compose">
      <section className="card preview">
        <div className="row wrap">
          {markable.map((f) => (
            <button key={f.id} className={f.id === fileId ? '' : 'secondary'} onClick={() => { setFileId(f.id); setPage(0); setDraft(null) }}>
              {f.filename}
            </button>
          ))}
          {count > 1 && (
            <span className="row pager">
              <button className="secondary square" aria-label="Vorige pagina" disabled={page === 0} onClick={() => { setPage(page - 1); setDraft(null) }}>
                ‹
              </button>
              pagina {page + 1} van {count}
              <button className="secondary square" aria-label="Volgende pagina" disabled={page >= count - 1} onClick={() => { setPage(page + 1); setDraft(null) }}>
                ›
              </button>
            </span>
          )}
        </div>
        {markable.length === 0 ? (
          <p className="muted">Blokken aanduiden kan in PDF's en afbeeldingen. Word- en Excel-bestanden hebben geen vaste pagina's.</p>
        ) : (
          <>
            <p className="muted small">Trek met de muis een kader over het stuk dat je in de DoC van ACE wilt overnemen.</p>
            <div ref={area} className="marker" onPointerDown={down} onPointerMove={move} onPointerUp={up}>
              {url ? <img src={url} alt={`Pagina ${page + 1}`} draggable={false} /> : <div className="marker-loading muted">Pagina laden…</div>}
              {here.map((b) => (
                <div
                  key={b.id}
                  className={`mark ${selected === b.id ? 'on' : ''}`}
                  style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%`, borderColor: colorOf(b.id) }}
                  onPointerDown={(e) => {
                    e.stopPropagation()
                    setSelected(b.id)
                  }}
                >
                  <span style={{ background: colorOf(b.id) }}>{b.slot}</span>
                </div>
              ))}
              {draft && (
                <div className="mark draft" style={{ left: `${draft.x * 100}%`, top: `${draft.y * 100}%`, width: `${draft.w * 100}%`, height: `${draft.h * 100}%` }}>
                  <span>nieuw blok</span>
                </div>
              )}
            </div>
          </>
        )}
      </section>
      <section className="stack">
        {draft && !drawing && <NewBlock slots={slots} page={page} onSave={save} onCancel={() => setDraft(null)} />}
        {doc.blocks.length === 0 && doc.previous_blocks > 0 && !draft && (
          <div className="card stack">
            <strong>De vorige versie had {doc.previous_blocks} {doc.previous_blocks === 1 ? 'blok' : 'blokken'}.</strong>
            <span className="muted small">Neem dezelfde kaders over; de tekst wordt opnieuw uit dit document gelezen. Kijk daarna na of ze nog juist staan.</span>
            <div className="buttons">
              <button onClick={() => api.copyPreviousBlocks(doc.id).then(onDoc, (err) => onError(errorText(err, 'Overnemen mislukt')))}>
                Blokken van de vorige versie overnemen
              </button>
            </div>
          </div>
        )}
        {doc.blocks.length === 0 && doc.previous_blocks === 0 && !draft && (
          <div className="card muted">
            Nog geen blokken. Duid bv. de wettelijke conformiteit of de samenstelling aan. In de sjabloonmaker zet je een
            "Leveranciersblok" met dezelfde naam op de plek waar het in de DoC moet komen.
          </div>
        )}
        {doc.blocks.map((b) => (
          <BlockCard
            key={b.id}
            b={b}
            color={colorOf(b.id)}
            open={selected === b.id}
            fileName={doc.files.find((f) => f.id === b.file_id)?.filename ?? ''}
            onOpen={() => {
              setSelected(selected === b.id ? null : b.id)
              setFileId(b.file_id)
              setPage(b.page)
            }}
            onDoc={onDoc}
            onError={onError}
          />
        ))}
      </section>
    </div>
  )
}

function NewBlock({ slots, page, onSave, onCancel }: { slots: string[]; page: number; onSave: (slot: string, mode: 'text' | 'image') => Promise<void>; onCancel: () => void }) {
  const [slot, setSlot] = useState('')
  const [mode, setMode] = useState<'text' | 'image'>('text')
  const [busy, setBusy] = useState(false)
  return (
    <form
      className="card stack newblock"
      onSubmit={async (e) => {
        e.preventDefault()
        if (!slot.trim()) return
        setBusy(true)
        await onSave(slot.trim(), mode)
        setBusy(false)
      }}
    >
      <h3>Nieuw blok · pagina {page + 1}</h3>
      <label>
        Gebruiken in het sjabloon als
        <input list="block-slots" autoFocus value={slot} maxLength={80} onChange={(e) => setSlot(e.target.value)} placeholder="bv. Wettelijke referenties" />
        <datalist id="block-slots">
          {slots.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
      </label>
      <fieldset className="stack plain">
        <legend>Overnemen als</legend>
        <label className="check">
          <input type="radio" checked={mode === 'text'} onChange={() => setMode('text')} /> Tekst, te vertalen naar NL, FR en EN
        </label>
        <label className="check">
          <input type="radio" checked={mode === 'image'} onChange={() => setMode('image')} /> Afbeelding van het kader (bv. een tabel die ongewijzigd mee moet)
        </label>
      </fieldset>
      <div className="buttons">
        <button type="button" className="secondary" onClick={onCancel}>
          Annuleren
        </button>
        <button disabled={busy || !slot.trim()}>{busy ? 'Bezig…' : 'Blok bewaren'}</button>
      </div>
    </form>
  )
}

function BlockCard({
  b,
  color,
  open,
  fileName,
  onOpen,
  onDoc,
  onError,
}: {
  b: api.SupplierBlock
  color: string
  open: boolean
  fileName: string
  onOpen: () => void
  onDoc: (d: api.DocDetail) => void
  onError: (e: string) => void
}) {
  const [lang, setLang] = useState<api.Language>('nl')
  const [text, setText] = useState(b[`text_${lang}`])
  const [image, setImage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [manual, setManual] = useState(false)
  useEffect(() => setText(b[`text_${lang}`]), [b, lang])
  useEffect(() => {
    if (open && b.mode === 'image' && b.has_image && !image) api.blockImageUrl(b.id).then(setImage, () => {})
  }, [open, b.mode, b.has_image, b.id, image])

  async function run(fn: () => Promise<api.DocDetail>) {
    setBusy(true)
    try {
      onDoc(await fn())
    } catch (err) {
      if (err instanceof api.ApiError && err.status === 409) setManual(true)
      else onError(errorText(err, 'Mislukt'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card stack blockcard" style={{ borderLeftColor: color }}>
      <button className="blockcard-head" onClick={onOpen} aria-expanded={open}>
        <span className="dot" style={{ background: color }} aria-hidden="true" />
        <strong>{b.slot}</strong>
        <span className="muted small">
          {b.mode === 'image' ? 'afbeelding' : 'tekst'} · {fileName} p. {b.page + 1}
        </span>
        {b.doubt && <span className="badge vraag">nakijken</span>}
      </button>
      {open && (
        <>
          {b.doubt && <p className="warning">{b.doubt}</p>}
          <label>
            Naam in het sjabloon
            <input defaultValue={b.slot} maxLength={80} onBlur={(e) => e.target.value.trim() && e.target.value.trim() !== b.slot && run(() => api.updateBlock(b.id, { slot: e.target.value.trim() }))} />
          </label>
          <div className="row">
            <label className="check">
              <input type="radio" checked={b.mode === 'text'} onChange={() => run(() => api.updateBlock(b.id, { mode: 'text' }))} /> Tekst
            </label>
            <label className="check">
              <input type="radio" checked={b.mode === 'image'} onChange={() => run(() => api.updateBlock(b.id, { mode: 'image' }))} /> Afbeelding
            </label>
          </div>
          {b.mode === 'image' ? (
            image ? <img className="blockimg" src={image} alt={`Uitsnede ${b.slot}`} /> : <p className="muted">Uitsnede laden…</p>
          ) : (
            <>
              <div className="row">
                {api.LANGUAGES.map((l) => (
                  <button key={l} className={l === lang ? '' : 'secondary'} onClick={() => setLang(l)}>
                    {LANG_NAME[l]}
                  </button>
                ))}
                <button className="secondary" disabled={busy} onClick={() => run(() => api.translateBlock(b.id))} title="De AI vertaalt naar NL, FR en EN">
                  {busy ? 'Bezig…' : 'Vertalen met AI'}
                </button>
              </div>
              <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} />
              <div className="buttons">
                <button disabled={text === b[`text_${lang}`]} onClick={() => run(() => api.updateBlock(b.id, { [`text_${lang}`]: text }))}>
                  Tekst {LANG_NAME[lang]} bewaren
                </button>
              </div>
              {b.original && b.original !== text && (
                <details>
                  <summary className="small">Origineel van de leverancier</summary>
                  <pre className="original">{b.original}</pre>
                </details>
              )}
              {manual && (
                <Manual
                  files={b.original ? [] : [{ name: `uitsnede ${b.slot}.png`, download: () => api.blockImageUrl(b.id).then((u) => window.open(u, '_blank')) }]}
                  getPrompt={() => api.blockManualPrompt(b.id)}
                  submit={(t) => api.blockManualResult(b.id, t)}
                  onDone={(d) => {
                    setManual(false)
                    onDoc(d)
                  }}
                />
              )}
            </>
          )}
          <div className="buttons">
            <button className="link danger" onClick={() => window.confirm(`Blok "${b.slot}" verwijderen?`) && run(() => api.deleteBlock(b.id))}>
              Blok verwijderen
            </button>
          </div>
        </>
      )}
    </div>
  )
}

// ---------- Stap 4: waarden en toetsing ----------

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

function ValuesStep({ doc, onDoc }: { doc: api.DocDetail; onDoc: (d: api.DocDetail) => void }) {
  const a = doc.analysis
  const [tab, setTab] = useState<'waarden' | 'toetsing' | 'wetgeving'>('waarden')
  if (!a) return <p className="muted">Nog geen analyse.</p>
  const reqName = (id: number) => doc.requirements[id] ?? `eis ${id}`
  return (
    <>
      <div className="row">
        <button className={tab === 'waarden' ? '' : 'secondary'} onClick={() => setTab('waarden')}>
          Waarden voor de DoC
        </button>
        <button className={tab === 'toetsing' ? '' : 'secondary'} onClick={() => setTab('toetsing')}>
          Toetsing ({a.checks.length})
        </button>
        <button className={tab === 'wetgeving' ? '' : 'secondary'} onClick={() => setTab('wetgeving')}>
          Wetgeving ({a.legal_references.length})
        </button>
      </div>
      {tab === 'waarden' && (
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
                  <FieldCell key={lang} doc={doc} f={f} lang={lang} onSaved={onDoc} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {tab === 'toetsing' && (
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
      )}
      {tab === 'wetgeving' && (
        <ul>
          {a.legal_references.map((r) => (
            <li key={r.reference}>
              <strong>{r.reference}</strong> {r.description_nl}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

// ---------- Stap 5: DoC maken ----------

function MakeStep({ doc, dossierId, items, onError }: { doc: api.DocDetail; dossierId: number; items: { item_num: string }[]; onError: (e: string) => void }) {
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
    api.updateDossier(dossierId, { template_set_id: id }).catch((err) => onError(errorText(err, 'Opslaan mislukt')))
  }

  async function generate(itemNum: string, lang: api.Language) {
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
      onError(errorText(err, 'DoC maken mislukt'))
    }
  }

  return (
    <>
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
      {doc.blocks.length > 0 && (
        <p className="muted small">Leveranciersblokken: {[...new Set(doc.blocks.map((b) => b.slot))].join(', ')}</p>
      )}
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
    </>
  )
}
