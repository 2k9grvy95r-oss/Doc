import { useEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent, type ReactNode } from 'react'
import * as api from '../api'
import { errorText } from './util'

type Lang = api.Language
const FIELD_MIME = 'application/x-docapp-field'
const BLOCK_MIME = 'application/x-docapp-block'
const MOVE_MIME = 'application/x-docapp-move'

const COLORS = ['1F2328', '1F3864', '2E5395', '003A70', 'C8102E', '116329', '7D4E00', '656D76']
const BACKGROUNDS = ['DBE7F5', 'EEF4FF', 'F5F6F8', 'E9F7EE', 'FFF8E6', 'FFEBE9']
const FONTS = ['Calibri', 'Arial', 'Verdana', 'Times New Roman', 'Georgia', 'Segoe UI']
const SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28]

const all = (nl: string, fr: string, en: string): api.Texts => ({ nl, fr, en })
const newId = () => 'b' + Math.random().toString(36).slice(2, 10)

type Preset = { name: string; make: () => api.Block }
const PRESETS: Preset[] = [
  { name: 'Titel', make: () => ({ id: newId(), type: 'text', text: all('Titel', 'Titre', 'Title'), style: { bold: true, size: 18, color: '1F3864', align: 'center' } }) },
  { name: 'Tussentitel', make: () => ({ id: newId(), type: 'text', text: all('Tussentitel', 'Sous-titre', 'Subtitle'), style: { bold: true, size: 14, color: '2E5395' } }) },
  { name: 'Tekst', make: () => ({ id: newId(), type: 'text', text: all('Tekst', 'Texte', 'Text'), style: {} }) },
  { name: 'Tabel met velden', make: () => ({ id: newId(), type: 'fields', rows: [], label_width: 35, borders: true }) },
  {
    name: 'Specificaties',
    make: () => ({ id: newId(), type: 'specs', rows: [], borders: true, label_width: 35, header: null, value_mode: 'lang' }),
  },
  {
    name: 'Wetgeving',
    make: () => ({
      id: newId(), type: 'legal', rows: [], borders: true, label_width: 30,
      header: { label: all('Referentie', 'Référence', 'Reference'), value: all('Wetgeving', 'Législation', 'Legislation') },
    }),
  },
  { name: 'Afbeelding', make: () => ({ id: newId(), type: 'image', image: null, width_mm: 40, style: { align: 'left' } }) },
  { name: 'Leveranciersblok', make: () => ({ id: newId(), type: 'supplier', slot: '' }) },
  { name: 'Pagina-einde', make: () => ({ id: newId(), type: 'pagebreak' }) },
  { name: 'Witruimte', make: () => ({ id: newId(), type: 'spacer' }) },
]

const BLOCK_NAMES: Record<api.BlockType, string> = {
  text: 'Tekst', fields: 'Tabel met velden', specs: 'Specificaties', legal: 'Wetgeving',
  image: 'Afbeelding', pagebreak: 'Pagina-einde', spacer: 'Witruimte', supplier: 'Leveranciersblok',
}

const hex = (c?: string | null) => (c ? `#${c.replace('#', '')}` : undefined)

function cssOf(style: api.Style | undefined, design: api.Design): CSSProperties {
  const s = style ?? {}
  return {
    fontWeight: s.bold ? 700 : undefined,
    fontStyle: s.italic ? 'italic' : undefined,
    textDecoration: s.underline ? 'underline' : undefined,
    fontSize: `${s.size ?? design.size}pt`,
    color: hex(s.color),
    background: hex(s.background),
    textAlign: s.align ?? undefined,
    fontFamily: s.font ?? undefined,
  }
}

function readImage(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    if (!/^image\/(png|jpeg|gif|bmp)$/.test(file.type)) return reject(new Error('Kies een PNG- of JPG-afbeelding'))
    if (file.size > 3 * 1024 * 1024) return reject(new Error('Afbeelding is groter dan 3 MB'))
    const r = new FileReader()
    r.onload = () => resolve(String(r.result))
    r.onerror = () => reject(new Error('Afbeelding lezen mislukt'))
    r.readAsDataURL(file)
  })
}

/** Tekst met **vet**, *cursief* en {{veld}} als chips. */
function RichText({ text, fields, sample, lang }: { text: string; fields: Map<string, FieldInfo>; sample: api.Sample | null; lang: Lang }) {
  const lines = (text || '').split('\n')
  return (
    <>
      {lines.map((line, i) => (
        <div key={i} className="tm-line">
          {line ? renderInline(line, fields, sample, lang) : ' '}
        </div>
      ))}
    </>
  )
}

function renderInline(line: string, fields: Map<string, FieldInfo>, sample: api.Sample | null, lang: Lang): ReactNode[] {
  const parts = line.split(/(\*\*.+?\*\*|\*.+?\*|\{\{\s*[a-z0-9_]+\s*\}\})/g)
  return parts.map((part, i) => {
    if (!part) return null
    const token = /^\{\{\s*([a-z0-9_]+)\s*\}\}$/.exec(part)
    if (token) return <Chip key={i} k={token[1]} fields={fields} sample={sample} lang={lang} />
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4)
      return <strong key={i}>{renderInline(part.slice(2, -2), fields, sample, lang)}</strong>
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2)
      return <em key={i}>{renderInline(part.slice(1, -1), fields, sample, lang)}</em>
    return <span key={i}>{part}</span>
  })
}

type FieldInfo = api.FieldDef & { source: api.FieldGroup['source'] }

function Chip({ k, fields, sample, lang }: { k: string; fields: Map<string, FieldInfo>; sample: api.Sample | null; lang: Lang }) {
  const f = fields.get(k)
  if (!f) return <span className="tm-chip unknown" title="Onbekend veld">{`{{${k}}}`}</span>
  const value = sample?.values[k]
  if (value) return <span className="tm-value" title={f.label[lang]}>{value}</span>
  return <span className={`tm-chip ${f.source}`}>{f.label[lang]}</span>
}

type Props = { set: api.TemplateSet; onClose: () => void; onChanged: () => void }

export default function TemplateEditor({ set, onClose, onChanged }: Props) {
  const [design, setDesign] = useState<api.Design | null>(null)
  const [groups, setGroups] = useState<api.FieldGroup[]>([])
  const [lang, setLang] = useState<Lang>('nl')
  const [selected, setSelected] = useState<string | null>(null)
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [filter, setFilter] = useState('')
  const [sampleItem, setSampleItem] = useState('')
  const [sample, setSample] = useState<api.Sample | null>(null)
  const [dropAt, setDropAt] = useState<number | null>(null)
  // Laatst gebruikte tekstvak, zodat vet/cursief en een aangeklikt veld op de selectie werken.
  const focused = useRef<{ el: HTMLTextAreaElement | HTMLInputElement; apply: (v: string) => void } | null>(null)

  useEffect(() => {
    Promise.all([api.getDesign(set.id), api.fieldCatalog()]).then(
      ([d, g]) => {
        setDesign(d)
        setGroups(g)
      },
      (err) => setError(errorText(err, 'Laden mislukt')),
    )
  }, [set.id])

  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const fields = useMemo(() => {
    const m = new Map<string, FieldInfo>()
    groups.forEach((g) => g.fields.forEach((f) => m.set(f.key, { ...f, source: g.source })))
    return m
  }, [groups])

  if (!design) return <section className="card">{error ? <p className="error">{error}</p> : 'Laden…'}</section>
  const d = design

  function change(next: api.Design) {
    setDesign(next)
    setDirty(true)
    setNotice('')
  }
  const block = d.blocks.find((b) => b.id === selected) ?? null
  function updateBlock(id: string, patch: Partial<api.Block>) {
    change({ ...d, blocks: d.blocks.map((b) => (b.id === id ? { ...b, ...patch } : b)) })
  }
  function updateStyle(patch: Partial<api.Style>) {
    if (!block) return
    updateBlock(block.id, { style: { ...(block.style ?? {}), ...patch } })
  }
  function insertBlock(b: api.Block, index?: number) {
    const at = index ?? (block ? d.blocks.indexOf(block) + 1 : d.blocks.length)
    const blocks = [...d.blocks]
    blocks.splice(at, 0, b)
    change({ ...d, blocks })
    setSelected(b.id)
  }
  function moveBlock(id: string, index: number) {
    const from = d.blocks.findIndex((b) => b.id === id)
    if (from < 0) return
    const blocks = [...d.blocks]
    const [b] = blocks.splice(from, 1)
    blocks.splice(index > from ? index - 1 : index, 0, b)
    change({ ...d, blocks })
  }
  function removeBlock(id: string) {
    change({ ...d, blocks: d.blocks.filter((b) => b.id !== id) })
    setSelected(null)
  }
  function duplicate(b: api.Block) {
    insertBlock({ ...structuredClone(b), id: newId() }, d.blocks.indexOf(b) + 1)
  }

  const token = (key: string) => `{{${key}}}`
  function fieldRow(key: string): api.DesignRow {
    const f = fields.get(key)
    return { label: f ? { ...f.label } : all(key, key, key), value: all(token(key), token(key), token(key)) }
  }

  /** Een veld neerzetten op een plek tussen blokken: nieuw tekstblok met dat veld. */
  function dropOnPage(e: DragEvent, index: number) {
    e.preventDefault()
    setDropAt(null)
    const move = e.dataTransfer.getData(MOVE_MIME)
    const preset = e.dataTransfer.getData(BLOCK_MIME)
    const field = e.dataTransfer.getData(FIELD_MIME)
    if (move) moveBlock(move, index)
    else if (preset) {
      const p = PRESETS.find((x) => x.name === preset)
      if (p) insertBlock(p.make(), index)
    } else if (field) insertBlock({ id: newId(), type: 'text', text: all(token(field), token(field), token(field)), style: {} }, index)
  }

  function insertField(key: string) {
    const target = focused.current
    if (target && document.body.contains(target.el)) {
      const el = target.el
      const start = el.selectionStart ?? el.value.length
      const end = el.selectionEnd ?? start
      target.apply(el.value.slice(0, start) + token(key) + el.value.slice(end))
      return
    }
    if (block && block.type === 'fields') updateBlock(block.id, { rows: [...(block.rows ?? []), fieldRow(key)] })
    else insertBlock({ id: newId(), type: 'text', text: all(token(key), token(key), token(key)), style: {} })
  }

  /** Vet/cursief op de geselecteerde tekst, of anders op het hele blok. */
  function mark(kind: 'bold' | 'italic') {
    const target = focused.current
    if (target && document.body.contains(target.el)) {
      const el = target.el
      const start = el.selectionStart ?? 0
      const end = el.selectionEnd ?? 0
      if (end > start) {
        const m = kind === 'bold' ? '**' : '*'
        target.apply(el.value.slice(0, start) + m + el.value.slice(start, end) + m + el.value.slice(end))
        return
      }
    }
    if (block) updateStyle({ [kind]: !block.style?.[kind] })
  }

  function track(el: HTMLTextAreaElement | HTMLInputElement, apply: (v: string) => void) {
    focused.current = { el, apply }
  }

  async function save(): Promise<boolean> {
    setBusy(true)
    setError('')
    try {
      setDesign(await api.saveDesign(set.id, d))
      setDirty(false)
      return true
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
      return false
    } finally {
      setBusy(false)
    }
  }

  async function publish() {
    if (!window.confirm(`Dit ontwerp in gebruik nemen voor "${set.name}"? Nieuwe DoC's gebruiken dan dit ontwerp (NL, FR en EN).`)) return
    if (!(await save())) return
    setBusy(true)
    try {
      await api.publishDesign(set.id)
      setNotice('In gebruik genomen. Nieuwe DoC\'s met dit sjabloon gebruiken nu dit ontwerp.')
      onChanged()
    } catch (err) {
      setError(errorText(err, 'In gebruik nemen mislukt'))
    } finally {
      setBusy(false)
    }
  }

  async function downloadWord() {
    if (dirty && !(await save())) return
    api.downloadDesign(set.id, lang, set.name).catch((err) => setError(errorText(err, 'Downloaden mislukt')))
  }

  async function loadSample(l: Lang = lang) {
    setError('')
    if (!sampleItem.trim()) return setSample(null)
    try {
      setSample(await api.sampleValues(sampleItem.trim(), l))
    } catch (err) {
      setError(errorText(err, 'Artikel niet gevonden'))
    }
  }

  function close() {
    if (dirty && !window.confirm('Er zijn wijzigingen die niet opgeslagen zijn. Toch sluiten?')) return
    onClose()
  }

  const q = filter.trim().toLowerCase()
  const style = block?.style ?? {}
  const textBlock = block && (block.type === 'text' || block.type === 'fields' || block.type === 'specs' || block.type === 'legal')

  return (
    <div className="tm">
      <div className="tm-top">
        <div className="row">
          <button className="link" onClick={close}>
            ← Sjablonen
          </button>
          <h2 className="tm-title">{set.name}</h2>
          {set.is_default && <span className="badge voldaan">standaard</span>}
          <div className="tm-tabs">
            {api.LANGUAGES.map((l) => (
              <button
                key={l}
                className={l === lang ? 'on' : ''}
                onClick={() => {
                  setLang(l)
                  if (sample) loadSample(l)
                }}
              >
                {l.toUpperCase()}
              </button>
            ))}
          </div>
          <form
            className="row tm-sample"
            onSubmit={(e) => {
              e.preventDefault()
              loadSample()
            }}
          >
            <input placeholder="Voorbeeld met artikel" value={sampleItem} onChange={(e) => setSampleItem(e.target.value)} />
            <button className="secondary">Toon</button>
            {sample && (
              <button type="button" className="link" onClick={() => setSample(null)}>
                Velden tonen
              </button>
            )}
          </form>
        </div>
        <div className="buttons wrap">
          <button className="secondary" onClick={downloadWord} disabled={busy}>
            Download als Word ({lang.toUpperCase()})
          </button>
          <button className="secondary" onClick={save} disabled={busy || !dirty}>
            {dirty ? 'Opslaan' : 'Opgeslagen'}
          </button>
          <button onClick={publish} disabled={busy}>
            In gebruik nemen
          </button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {notice && <p className="tm-notice">{notice}</p>}

      <div className="tm-toolbar">
        <select value={style.font ?? ''} disabled={!textBlock} onChange={(e) => updateStyle({ font: e.target.value || null })} title="Lettertype">
          <option value="">{d.font}</option>
          {FONTS.filter((f) => f !== d.font).map((f) => (
            <option key={f}>{f}</option>
          ))}
        </select>
        <select
          value={style.size ?? ''}
          disabled={!textBlock}
          onChange={(e) => updateStyle({ size: e.target.value ? Number(e.target.value) : null })}
          title="Tekstgrootte"
        >
          <option value="">{d.size} pt</option>
          {SIZES.map((s) => (
            <option key={s} value={s}>
              {s} pt
            </option>
          ))}
        </select>
        <span className="tm-sep" />
        <button className={`tm-tool ${style.bold ? 'on' : ''}`} disabled={!textBlock} onMouseDown={(e) => e.preventDefault()} onClick={() => mark('bold')} title="Vet (selectie of blok)">
          <b>B</b>
        </button>
        <button className={`tm-tool ${style.italic ? 'on' : ''}`} disabled={!textBlock} onMouseDown={(e) => e.preventDefault()} onClick={() => mark('italic')} title="Cursief (selectie of blok)">
          <i>I</i>
        </button>
        <button className={`tm-tool ${style.underline ? 'on' : ''}`} disabled={!textBlock} onClick={() => updateStyle({ underline: !style.underline })} title="Onderlijnd">
          <u>U</u>
        </button>
        <span className="tm-sep" />
        <span className="muted small">Kleur</span>
        {COLORS.map((c) => (
          <button
            key={c}
            className={`tm-swatch ${style.color === c ? 'on' : ''}`}
            style={{ background: `#${c}` }}
            disabled={!textBlock}
            onClick={() => updateStyle({ color: c === '1F2328' ? null : c })}
            title={`#${c}`}
          />
        ))}
        <input type="color" className="tm-color" disabled={!textBlock} value={hex(style.color) ?? '#1f2328'} onChange={(e) => updateStyle({ color: e.target.value.slice(1).toUpperCase() })} title="Andere kleur" />
        <span className="muted small">Achtergrond</span>
        <button className={`tm-swatch none ${!style.background ? 'on' : ''}`} disabled={!textBlock} onClick={() => updateStyle({ background: null })} title="Geen" />
        {BACKGROUNDS.map((c) => (
          <button key={c} className={`tm-swatch ${style.background === c ? 'on' : ''}`} style={{ background: `#${c}` }} disabled={!textBlock} onClick={() => updateStyle({ background: c })} title={`#${c}`} />
        ))}
        <span className="tm-sep" />
        {(['left', 'center', 'right', 'justify'] as const).map((a) => (
          <button key={a} className={`tm-tool wide ${(style.align ?? 'left') === a ? 'on' : ''}`} disabled={!block || block.type === 'pagebreak'} onClick={() => updateStyle({ align: a })}>
            {{ left: 'Links', center: 'Midden', right: 'Rechts', justify: 'Uitvullen' }[a]}
          </button>
        ))}
        <span className="tm-sep" />
        <button className="tm-tool wide" onClick={() => insertBlock(PRESETS.find((p) => p.name === 'Pagina-einde')!.make())}>
          Pagina-einde invoegen
        </button>
      </div>

      <div className="tm-body">
        <aside className="tm-panel">
          <p className="muted small">Sleep een blok naar de pagina, of een veld in een tekst of tabel. Klikken voegt het toe bij de selectie.</p>
          <h3>Blokken</h3>
          <div className="tm-grid">
            {PRESETS.map((p) => (
              <span
                key={p.name}
                className="tm-chip block"
                draggable
                onDragStart={(e) => e.dataTransfer.setData(BLOCK_MIME, p.name)}
                onClick={() => insertBlock(p.make())}
              >
                {p.name}
              </span>
            ))}
          </div>
          <input placeholder="Zoek een veld…" value={filter} onChange={(e) => setFilter(e.target.value)} />
          {groups.map((g) => {
            const list = g.fields.filter((f) => !q || f.label[lang].toLowerCase().includes(q) || f.key.includes(q))
            if (!list.length) return null
            return (
              <div key={g.name}>
                <h3>{g.name}</h3>
                <div className="tm-wrap">
                  {list.map((f) => (
                    <span
                      key={f.key}
                      className={`tm-chip ${g.source}`}
                      draggable
                      title={`{{${f.key}}}`}
                      onDragStart={(e) => {
                        e.dataTransfer.setData(FIELD_MIME, f.key)
                        e.dataTransfer.setData('text/plain', token(f.key))
                      }}
                      onClick={() => insertField(f.key)}
                    >
                      {f.label[lang]}
                    </span>
                  ))}
                </div>
              </div>
            )
          })}
          <p className="muted small">
            De lijsten "Specificaties" en "Wetgeving" zijn eigen blokken: één rij per specificatie of per wet uit de leveranciers-DoC.
          </p>
        </aside>

        <div className="tm-canvas" onClick={() => setSelected(null)}>
          <div className="tm-page" style={{ fontFamily: d.font, fontSize: `${d.size}pt`, padding: `${d.margin_mm * 2}px` }}>
            {d.header_image && (
              <div className="tm-header" style={{ textAlign: d.header_align }} onClick={(e) => { e.stopPropagation(); setSelected(null) }}>
                <img src={d.header_image} alt="Logo" style={{ width: `${d.header_width_mm * 2.6}px` }} />
              </div>
            )}
            {d.blocks.map((b, i) => (
              <div key={b.id}>
                <DropLine active={dropAt === i} onOver={() => setDropAt(i)} onLeave={() => setDropAt(null)} onDrop={(e) => dropOnPage(e, i)} />
                <BlockView
                  b={b}
                  design={d}
                  lang={lang}
                  selected={b.id === selected}
                  fields={fields}
                  sample={sample}
                  onSelect={() => {
                    if (b.id !== selected) focused.current = null
                    setSelected(b.id)
                  }}
                  onChange={(patch) => updateBlock(b.id, patch)}
                  onTrack={track}
                  fieldRow={fieldRow}
                />
              </div>
            ))}
            <DropLine
              active={dropAt === d.blocks.length}
              last
              onOver={() => setDropAt(d.blocks.length)}
              onLeave={() => setDropAt(null)}
              onDrop={(e) => dropOnPage(e, d.blocks.length)}
            />
            <div className="tm-footer" style={{ fontSize: '8pt' }}>
              <RichText text={d.footer[lang] ?? ''} fields={fields} sample={sample} lang={lang} />
              {d.page_numbers && <div>{{ nl: 'Pagina 1 van 3', fr: 'Page 1 de 3', en: 'Page 1 of 3' }[lang]}</div>}
            </div>
          </div>
        </div>

        <aside className="tm-panel">
          {block ? (
            <BlockSettings
              b={block}
              lang={lang}
              onChange={(patch) => updateBlock(block.id, patch)}
              onMoveUp={() => moveBlock(block.id, Math.max(0, d.blocks.indexOf(block) - 1))}
              onMoveDown={() => moveBlock(block.id, d.blocks.indexOf(block) + 2)}
              onDuplicate={() => duplicate(block)}
              onRemove={() => removeBlock(block.id)}
              onError={setError}
            />
          ) : (
            <PageSettings d={d} lang={lang} onChange={change} onError={setError} onTrack={track} />
          )}
        </aside>
      </div>
    </div>
  )
}

function DropLine({ active, last, onOver, onLeave, onDrop }: { active: boolean; last?: boolean; onOver: () => void; onLeave: () => void; onDrop: (e: DragEvent) => void }) {
  return (
    <div
      className={`tm-drop ${active ? 'on' : ''} ${last ? 'last' : ''}`}
      onDragOver={(e) => {
        e.preventDefault()
        onOver()
      }}
      onDragLeave={onLeave}
      onDrop={onDrop}
    >
      {active ? 'Hier neerzetten' : last ? 'Sleep een blok of veld hierheen' : ''}
    </div>
  )
}

type Track = (el: HTMLTextAreaElement | HTMLInputElement, apply: (v: string) => void) => void

/** Tekstvak dat groeit; velden kunnen erin gesleept worden (de browser zet {{veld}} op de plek van de muis). */
function TextBox({ value, onChange, onTrack, multiline = true, placeholder, style }: { value: string; onChange: (v: string) => void; onTrack: Track; multiline?: boolean; placeholder?: string; style?: CSSProperties }) {
  const ref = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    const el = ref.current
    if (el) {
      el.style.height = 'auto'
      el.style.height = `${el.scrollHeight + 2}px`
    }
  }, [value])
  const common = {
    value,
    placeholder,
    onChange: (e: { target: { value: string } }) => onChange(e.target.value),
    onFocus: (e: { target: HTMLTextAreaElement | HTMLInputElement }) => onTrack(e.target, onChange),
    onSelect: (e: { currentTarget: HTMLTextAreaElement | HTMLInputElement }) => onTrack(e.currentTarget, onChange),
    onClick: (e: { stopPropagation: () => void }) => e.stopPropagation(),
  }
  return multiline ? <textarea ref={ref} className="tm-edit" rows={1} style={style} {...common} /> : <input className="tm-edit" style={style} {...common} />
}

type BlockViewProps = {
  b: api.Block
  design: api.Design
  lang: Lang
  selected: boolean
  fields: Map<string, FieldInfo>
  sample: api.Sample | null
  onSelect: () => void
  onChange: (patch: Partial<api.Block>) => void
  onTrack: Track
  fieldRow: (key: string) => api.DesignRow
}

function BlockView({ b, design, lang, selected, fields, sample, onSelect, onChange, onTrack, fieldRow }: BlockViewProps) {
  const css = cssOf(b.style, design)
  const setText = (v: string) => onChange({ text: { ...(b.text ?? {}), [lang]: v } })
  const [over, setOver] = useState(false)

  let content: ReactNode
  if (b.type === 'text') {
    content = selected ? (
      <TextBox value={b.text?.[lang] ?? ''} onChange={setText} onTrack={onTrack} style={css} />
    ) : (
      <div style={css}>
        <RichText text={b.text?.[lang] ?? ''} fields={fields} sample={sample} lang={lang} />
      </div>
    )
  } else if (b.type === 'pagebreak') {
    content = <div className="tm-break">Pagina-einde · volgende pagina</div>
  } else if (b.type === 'spacer') {
    content = <div className="tm-spacer" />
  } else if (b.type === 'supplier') {
    content = (
      <div className="tm-placeholder supplier">
        Leveranciersblok: <strong>{b.slot || 'kies rechts een naam'}</strong>
        <div className="small">Hier komt het stuk dat in het dossier onder deze naam aangeduid is.</div>
      </div>
    )
  } else if (b.type === 'image') {
    content = (
      <div style={{ textAlign: b.style?.align ?? 'left' }}>
        {b.image ? <img src={b.image} alt="" style={{ width: `${(b.width_mm ?? 40) * 2.6}px`, maxWidth: '100%' }} /> : <div className="tm-placeholder">Afbeelding: kies een bestand rechts</div>}
      </div>
    )
  } else {
    content = <TableView b={b} design={design} lang={lang} selected={selected} fields={fields} sample={sample} onChange={onChange} onTrack={onTrack} />
  }

  // Een veld op een tabel laten vallen voegt een rij toe (behalve in een tekstvak: daar zet de browser het in de tekst).
  function drop(e: DragEvent) {
    setOver(false)
    const key = e.dataTransfer.getData(FIELD_MIME)
    if (!key || (e.target as HTMLElement).closest('textarea, input')) return
    e.preventDefault()
    e.stopPropagation()
    if (b.type === 'fields' || b.type === 'specs') onChange({ rows: [...(b.rows ?? []), fieldRow(key)] })
    else if (b.type === 'text') setText(`${b.text?.[lang] ?? ''}{{${key}}}`)
  }

  return (
    <div
      className={`tm-block ${selected ? 'selected' : ''} ${over ? 'over' : ''}`}
      onClick={(e) => {
        e.stopPropagation()
        onSelect()
      }}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes(FIELD_MIME)) {
          e.preventDefault()
          setOver(true)
        }
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
    >
      <span
        className="tm-handle"
        draggable
        onDragStart={(e) => {
          e.dataTransfer.setData(MOVE_MIME, b.id)
          e.dataTransfer.effectAllowed = 'move'
        }}
        title="Sleep om te verplaatsen"
      >
        ⋮⋮
      </span>
      {selected && <span className="tm-label">{BLOCK_NAMES[b.type]}</span>}
      {content}
    </div>
  )
}

function TableView({ b, design, lang, selected, fields, sample, onChange, onTrack }: Omit<BlockViewProps, 'onSelect' | 'fieldRow'>) {
  const css = cssOf(b.style, design)
  const labelCss: CSSProperties = { ...css, fontWeight: b.label_bold || b.style?.bold ? 700 : undefined, background: hex(b.label_background), width: `${b.label_width ?? 35}%` }
  const rows = b.rows ?? []
  const border = b.borders !== false ? 'tm-table bordered' : 'tm-table'
  const setRow = (i: number, part: 'label' | 'value', v: string) =>
    onChange({ rows: rows.map((r, j) => (j === i ? { ...r, [part]: { ...r[part], [lang]: v } } : r)) })
  const setHeader = (part: 'label' | 'value', v: string) => {
    const h = b.header ?? { label: {}, value: {} }
    onChange({ header: { ...h, [part]: { ...h[part], [lang]: v } } })
  }
  const cell = (text: string, edit: (v: string) => void, style: CSSProperties) =>
    selected ? <TextBox value={text} onChange={edit} onTrack={onTrack} style={style} /> : <RichText text={text} fields={fields} sample={sample} lang={lang} />

  const loop =
    b.type === 'specs'
      ? sample?.specs.length
        ? sample.specs.map((s, i) => (
            <tr key={`s${i}`}>
              <td style={labelCss}>{s.label}</td>
              <td style={css}>{b.value_mode === 'all' ? s.value_all : s.value}</td>
            </tr>
          ))
        : [
            <tr key="loop" className="tm-loop">
              <td colSpan={2}>Eén rij per E-SHOP-specificatie: naam | waarde {b.value_mode === 'all' ? '(alle talen)' : `(${lang.toUpperCase()})`}</td>
            </tr>,
          ]
      : [
          <tr key="loop" className="tm-loop supplier">
            <td colSpan={2}>Eén rij per wet uit de leveranciers-DoC: referentie | omschrijving</td>
          </tr>,
        ]

  return (
    <table className={border}>
      <tbody>
        {b.type !== 'fields' && (selected || b.header?.label[lang] || b.header?.value[lang]) && (
          <tr>
            <td style={{ ...labelCss, fontWeight: 700 }}>{cell(b.header?.label[lang] ?? '', (v) => setHeader('label', v), labelCss)}</td>
            <td style={{ ...css, fontWeight: 700, background: hex(b.label_background) }}>{cell(b.header?.value[lang] ?? '', (v) => setHeader('value', v), css)}</td>
          </tr>
        )}
        {b.type !== 'fields' && loop}
        {rows.map((r, i) => (
          <tr key={i}>
            <td style={labelCss}>{cell(r.label[lang] ?? '', (v) => setRow(i, 'label', v), labelCss)}</td>
            <td style={css}>
              <div className="tm-cell">
                {cell(r.value[lang] ?? '', (v) => setRow(i, 'value', v), css)}
                {selected && (
                  <button className="link small" title="Rij verwijderen" onClick={() => onChange({ rows: rows.filter((_, j) => j !== i) })}>
                    ✕
                  </button>
                )}
              </div>
            </td>
          </tr>
        ))}
        {selected && b.type !== 'legal' && (
          <tr className="tm-addrow">
            <td colSpan={2}>
              Sleep een veld hierheen voor een nieuwe rij, of{' '}
              <button className="link small" onClick={() => onChange({ rows: [...rows, { label: {}, value: {} }] })}>
                lege rij toevoegen
              </button>
            </td>
          </tr>
        )}
      </tbody>
    </table>
  )
}

type SettingsProps = {
  b: api.Block
  lang: Lang
  onChange: (patch: Partial<api.Block>) => void
  onMoveUp: () => void
  onMoveDown: () => void
  onDuplicate: () => void
  onRemove: () => void
  onError: (e: string) => void
}

function SlotPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [slots, setSlots] = useState<string[]>([])
  useEffect(() => {
    api.blockSlots().then(setSlots, () => setSlots([]))
  }, [])
  return (
    <>
      <label>
        Naam van het blok
        <input list="tm-slots" value={value} maxLength={80} onChange={(e) => onChange(e.target.value)} placeholder="bv. Wettelijke referenties" />
        <datalist id="tm-slots">
          {slots.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
      </label>
      <p className="muted small">
        In een dossier duid je in de leveranciers-DoC een stuk aan en geef je het deze naam. Bij het maken van de DoC komt dat stuk
        hier: vertaalde tekst of de uitsnede als afbeelding.
      </p>
    </>
  )
}

function BlockSettings({ b, onChange, onMoveUp, onMoveDown, onDuplicate, onRemove, onError }: SettingsProps) {
  const isTable = b.type === 'fields' || b.type === 'specs' || b.type === 'legal'
  return (
    <div className="stack">
      <h3>{BLOCK_NAMES[b.type]}</h3>
      {b.type === 'text' && (
        <p className="muted small">
          Klik in de tekst op de pagina om te typen. Sleep velden in de tekst. Selecteer tekst en klik B voor vet. De tekst geldt
          voor de taal bovenaan; vul elke taal in.
        </p>
      )}
      {isTable && (
        <>
          <label>
            Breedte eerste kolom: {b.label_width ?? 35}%
            <input type="range" min={10} max={90} value={b.label_width ?? 35} onChange={(e) => onChange({ label_width: Number(e.target.value) })} />
          </label>
          <label className="check">
            <input type="checkbox" checked={b.borders !== false} onChange={(e) => onChange({ borders: e.target.checked })} /> Randen tonen
          </label>
          <label className="check">
            <input type="checkbox" checked={!!b.label_bold} onChange={(e) => onChange({ label_bold: e.target.checked })} /> Eerste kolom vet
          </label>
          <div>
            <div className="small">Achtergrond eerste kolom</div>
            <div className="tm-wrap">
              <button className={`tm-swatch none ${!b.label_background ? 'on' : ''}`} onClick={() => onChange({ label_background: null })} title="Geen" />
              {BACKGROUNDS.map((c) => (
                <button key={c} className={`tm-swatch ${b.label_background === c ? 'on' : ''}`} style={{ background: `#${c}` }} onClick={() => onChange({ label_background: c })} />
              ))}
            </div>
          </div>
        </>
      )}
      {b.type === 'supplier' && <SlotPicker value={b.slot ?? ''} onChange={(slot) => onChange({ slot })} />}
      {b.type === 'specs' && (
        <>
          <label>
            Waarde van de specificatie
            <select value={b.value_mode ?? 'lang'} onChange={(e) => onChange({ value_mode: e.target.value as 'lang' | 'all' })}>
              <option value="lang">In de taal van de DoC</option>
              <option value="all">Alle talen samen (NL / FR / EN)</option>
            </select>
          </label>
          <p className="muted small">Rijen die je zelf toevoegt (bv. gewicht) komen onder de specificaties.</p>
        </>
      )}
      {b.type === 'image' && (
        <>
          <label className="upload">
            {b.image ? 'Andere afbeelding' : 'Afbeelding kiezen'}
            <input
              type="file"
              accept="image/png,image/jpeg"
              hidden
              onChange={(e) => {
                const file = e.target.files?.[0]
                e.target.value = ''
                if (file) readImage(file).then((image) => onChange({ image }), (err) => onError(errorText(err, 'Mislukt')))
              }}
            />
          </label>
          <label>
            Breedte: {b.width_mm ?? 40} mm
            <input type="range" min={10} max={170} value={b.width_mm ?? 40} onChange={(e) => onChange({ width_mm: Number(e.target.value) })} />
          </label>
        </>
      )}
      <div className="buttons wrap">
        <button className="secondary" onClick={onMoveUp}>↑</button>
        <button className="secondary" onClick={onMoveDown}>↓</button>
        <button className="secondary" onClick={onDuplicate}>Dupliceren</button>
        <button className="danger" onClick={onRemove}>Verwijderen</button>
      </div>
    </div>
  )
}

function PageSettings({ d, lang, onChange, onError, onTrack }: { d: api.Design; lang: Lang; onChange: (d: api.Design) => void; onError: (e: string) => void; onTrack: Track }) {
  return (
    <div className="stack">
      <h3>Pagina</h3>
      <p className="muted small">Klik op een blok op de pagina om het aan te passen.</p>
      <label>
        Lettertype
        <select value={d.font} onChange={(e) => onChange({ ...d, font: e.target.value })}>
          {FONTS.map((f) => (
            <option key={f}>{f}</option>
          ))}
        </select>
      </label>
      <label>
        Tekstgrootte
        <select value={d.size} onChange={(e) => onChange({ ...d, size: Number(e.target.value) })}>
          {SIZES.map((s) => (
            <option key={s} value={s}>
              {s} pt
            </option>
          ))}
        </select>
      </label>
      <label>
        Marges: {d.margin_mm} mm
        <input type="range" min={5} max={40} value={d.margin_mm} onChange={(e) => onChange({ ...d, margin_mm: Number(e.target.value) })} />
      </label>
      <h3>Logo bovenaan elke pagina</h3>
      <div className="buttons wrap">
        <label className="upload">
          {d.header_image ? 'Ander logo' : 'Logo kiezen'}
          <input
            type="file"
            accept="image/png,image/jpeg"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (file) readImage(file).then((img) => onChange({ ...d, header_image: img }), (err) => onError(errorText(err, 'Mislukt')))
            }}
          />
        </label>
        {d.header_image && (
          <button className="link" onClick={() => onChange({ ...d, header_image: null })}>
            Geen logo
          </button>
        )}
      </div>
      {d.header_image && (
        <>
          <label>
            Breedte: {d.header_width_mm} mm
            <input type="range" min={10} max={170} value={d.header_width_mm} onChange={(e) => onChange({ ...d, header_width_mm: Number(e.target.value) })} />
          </label>
          <label>
            Plaats
            <select value={d.header_align} onChange={(e) => onChange({ ...d, header_align: e.target.value as api.Design['header_align'] })}>
              <option value="left">Links</option>
              <option value="center">Midden</option>
              <option value="right">Rechts</option>
            </select>
          </label>
        </>
      )}
      <h3>Voettekst ({lang.toUpperCase()})</h3>
      <TextBox value={d.footer[lang] ?? ''} onChange={(v) => onChange({ ...d, footer: { ...d.footer, [lang]: v } })} onTrack={onTrack} />
      <label className="check">
        <input type="checkbox" checked={d.page_numbers} onChange={(e) => onChange({ ...d, page_numbers: e.target.checked })} /> Paginanummer (pagina X van Y)
      </label>
    </div>
  )
}
