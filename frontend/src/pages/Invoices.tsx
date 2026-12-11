import { useCallback, useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import { useIdSegment, useSegment } from '../nav'
import { errorText, formatDate, usePolling } from './util'
import Manual from './Manual'

const STATUS: Record<api.InvoiceStatus, string> = {
  niet_herkend: 'Niet herkend',
  te_keuren: 'Te goedkeuren',
  op_wacht: 'Op wacht',
  goedgekeurd: 'Klaar om in te boeken',
  ingeboekt: 'Ingeboekt',
  geweigerd: 'Geweigerd',
}
const STATUS_BADGE: Record<api.InvoiceStatus, string> = {
  niet_herkend: 'niet_voldaan',
  te_keuren: 'vraag',
  op_wacht: 'voorwaardelijk',
  goedgekeurd: 'voldaan',
  ingeboekt: '',
  geweigerd: 'niet_voldaan',
}
const KIND: Record<api.InvoiceKind, string> = {
  auto: 'Automatisch (bestelbon = goederen)',
  goederen: 'Altijd goederen',
  diensten: 'Altijd diensten',
}

const money = (n: number | null | undefined, cur = 'EUR') =>
  n == null ? '–' : n.toLocaleString('nl-BE', { style: 'currency', currency: cur || 'EUR', minimumFractionDigits: 2 })
const num = (n: number | null | undefined, max = 3) => (n == null ? '–' : n.toLocaleString('nl-BE', { maximumFractionDigits: max }))
const price = (n: number | null | undefined) => (n == null ? '–' : '€ ' + n.toLocaleString('nl-BE', { minimumFractionDigits: 2, maximumFractionDigits: 6 }))
const toNum = (s: string) => (s.trim() === '' ? null : Number(s.replace(/\./g, '').replace(',', '.')))
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

function Badge({ status }: { status: api.InvoiceStatus }) {
  return <span className={`badge ${STATUS_BADGE[status]}`}>{STATUS[status]}</span>
}

function Title({ inv }: { inv: api.InvoiceSummary }) {
  return (
    <>
      <strong>{inv.supplier_name || inv.mail_from || 'Onbekende leverancier'}</strong> · {inv.doc_type === 'creditnota' ? 'creditnota ' : ''}
      {inv.invoice_number || 'zonder nummer'}
    </>
  )
}

// ---------- één factuur ----------

function HeaderEditor({ inv, onSaved }: { inv: api.InvoiceDetail; onSaved: (d: api.InvoiceDetail) => void }) {
  const [form, setForm] = useState({
    supplier_num: inv.supplier_num,
    supplier_name: inv.supplier_name,
    invoice_number: inv.invoice_number,
    doc_type: inv.doc_type,
    invoice_date: inv.invoice_date ?? '',
    due_date: inv.due_date ?? '',
    total_excl: inv.total_excl?.toString().replace('.', ',') ?? '',
    total_incl: inv.total_incl?.toString().replace('.', ',') ?? '',
    po_num: inv.po_num,
  })
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<api.SupplierSummary[]>([])
  const [error, setError] = useState('')
  const set = (k: keyof typeof form, v: string) => setForm((f) => ({ ...f, [k]: v }))

  async function search(e: FormEvent) {
    e.preventDefault()
    try {
      setFound(await api.invoiceErpSuppliers(query))
    } catch (err) {
      setError(errorText(err, 'Zoeken mislukt'))
    }
  }
  async function save(e: FormEvent) {
    e.preventDefault()
    setError('')
    try {
      onSaved(
        await api.editInvoice(inv.id, {
          ...form,
          invoice_date: form.invoice_date || null,
          due_date: form.due_date || null,
          total_excl: toNum(form.total_excl),
          total_incl: toNum(form.total_incl),
        }),
      )
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  return (
    <div className="card stack" style={{ background: 'var(--surface-2)' }}>
      <h3 style={{ margin: 0 }}>Aanvullen (inboeker)</h3>
      <form className="row" onSubmit={search}>
        <label>
          Leverancier zoeken in Adequat
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="naam of nummer" />
        </label>
        <button className="secondary">Zoeken</button>
        {found.length > 0 && (
          <select
            aria-label="Gevonden leveranciers"
            onChange={(e) => {
              const s = found.find((x) => x.supplier_num === e.target.value)
              if (s) setForm((f) => ({ ...f, supplier_num: s.supplier_num, supplier_name: s.name }))
            }}
            defaultValue=""
          >
            <option value="">Kies…</option>
            {found.map((s) => (
              <option key={s.supplier_num} value={s.supplier_num}>
                {s.name} ({s.supplier_num})
              </option>
            ))}
          </select>
        )}
      </form>
      <form className="stack" onSubmit={save}>
        <div className="row">
          <label>
            Leverancier
            <input value={form.supplier_name} readOnly={!!form.supplier_num} onChange={(e) => set('supplier_name', e.target.value)} />
          </label>
          <label>
            Nr. Adequat
            <input value={form.supplier_num} onChange={(e) => set('supplier_num', e.target.value)} style={{ width: 100 }} />
          </label>
          <label>
            Soort
            <select value={form.doc_type} onChange={(e) => set('doc_type', e.target.value)}>
              <option value="factuur">Factuur</option>
              <option value="creditnota">Creditnota</option>
            </select>
          </label>
          <label>
            Nummer
            <input value={form.invoice_number} onChange={(e) => set('invoice_number', e.target.value)} />
          </label>
          <label>
            Bestelbon
            <input value={form.po_num} onChange={(e) => set('po_num', e.target.value)} style={{ width: 110 }} />
          </label>
        </div>
        <div className="row">
          <label>
            Factuurdatum
            <input type="date" value={form.invoice_date} onChange={(e) => set('invoice_date', e.target.value)} />
          </label>
          <label>
            Vervaldatum
            <input type="date" value={form.due_date} onChange={(e) => set('due_date', e.target.value)} />
          </label>
          <label>
            Excl. btw
            <input value={form.total_excl} onChange={(e) => set('total_excl', e.target.value)} style={{ width: 120 }} />
          </label>
          <label>
            Incl. btw
            <input value={form.total_incl} onChange={(e) => set('total_incl', e.target.value)} style={{ width: 120 }} />
          </label>
          <button>Opslaan en opnieuw vergelijken</button>
        </div>
        {error && <p className="error">{error}</p>}
      </form>
    </div>
  )
}

function LinesEditor({ inv, onSaved }: { inv: api.InvoiceDetail; onSaved: (d: api.InvoiceDetail) => void }) {
  const blank = { description: '', item_num: '', quantity: '', unit_price: '', amount: '' }
  const [rows, setRows] = useState(
    inv.lines_detail.length
      ? inv.lines_detail.map((l) => ({
          description: l.description,
          item_num: l.item_num,
          quantity: l.quantity?.toString().replace('.', ',') ?? '',
          unit_price: l.unit_price?.toString().replace('.', ',') ?? '',
          amount: l.amount?.toString().replace('.', ',') ?? '',
        }))
      : [blank],
  )
  const [error, setError] = useState('')
  const set = (i: number, k: keyof typeof blank, v: string) => setRows((r) => r.map((x, j) => (j === i ? { ...x, [k]: v } : x)))

  async function save() {
    setError('')
    try {
      onSaved(
        await api.setInvoiceLines(
          inv.id,
          rows
            .filter((r) => r.description || r.item_num || r.amount)
            .map((r) => ({
              description: r.description,
              item_num: r.item_num,
              quantity: toNum(r.quantity),
              unit_price: toNum(r.unit_price),
              amount: toNum(r.amount),
              po_line: null,
            })),
        ),
      )
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  return (
    <div className="card stack" style={{ background: 'var(--surface-2)' }}>
      <h3 style={{ margin: 0 }}>Lijnen invullen (pdf zonder Peppol)</h3>
      <table>
        <thead>
          <tr>
            <th>Omschrijving</th>
            <th>Artikel ACE</th>
            <th>Aantal</th>
            <th>Prijs/st</th>
            <th>Bedrag</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="static">
              <td>
                <input aria-label="Omschrijving" value={r.description} onChange={(e) => set(i, 'description', e.target.value)} style={{ width: '100%' }} />
              </td>
              <td>
                <input aria-label="Artikel" value={r.item_num} onChange={(e) => set(i, 'item_num', e.target.value)} style={{ width: 110 }} />
              </td>
              <td>
                <input aria-label="Aantal" value={r.quantity} onChange={(e) => set(i, 'quantity', e.target.value)} style={{ width: 90 }} />
              </td>
              <td>
                <input aria-label="Prijs" value={r.unit_price} onChange={(e) => set(i, 'unit_price', e.target.value)} style={{ width: 90 }} />
              </td>
              <td>
                <input aria-label="Bedrag" value={r.amount} onChange={(e) => set(i, 'amount', e.target.value)} style={{ width: 100 }} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="buttons">
        <button className="secondary" onClick={() => setRows((r) => [...r, blank])}>
          Lijn toevoegen
        </button>
        <button onClick={save}>Lijnen opslaan</button>
      </div>
      {error && <p className="error">{error}</p>}
    </div>
  )
}

export function InvoiceView({ id, onChanged }: { id: number; onChanged: () => void }) {
  const [inv, setInv] = useState<api.InvoiceDetail | null>(null)
  const [remark, setRemark] = useState('')
  const [booking, setBooking] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const reloadAi = useCallback(() => {
    api.getInvoice(id).then((d) => {
      setInv(d)
      if (d.ai_status !== 'nieuw' && d.ai_status !== 'bezig') onChanged()
    }, () => undefined)
  }, [id, onChanged])
  usePolling(!!inv && (inv.ai_status === 'nieuw' || inv.ai_status === 'bezig'), reloadAi)

  useEffect(() => {
    setInv(null)
    setError('')
    api.getInvoice(id).then(
      (d) => {
        setInv(d)
        setRemark(d.remark)
        setBooking('')
      },
      (err) => setError(errorText(err, 'Laden mislukt')),
    )
  }, [id])

  async function act(fn: () => Promise<api.InvoiceDetail>) {
    setBusy(true)
    setError('')
    try {
      setInv(await fn())
      onChanged()
    } catch (err) {
      setError(errorText(err, 'Mislukt'))
    } finally {
      setBusy(false)
    }
  }
  function saved(d: api.InvoiceDetail) {
    setInv(d)
    onChanged()
  }

  if (!inv) return <section className="card">{error ? <p className="error">{error}</p> : <p className="muted">Laden…</p>}</section>
  const diffs = inv.lines_detail.filter((l) => l.match === 'verschil').length
  const goods = inv.kind === 'goederen'

  return (
    <section className="card stack">
      <div className="row spread">
        <div>
          <h2 style={{ marginBottom: 4 }}>
            <Title inv={inv} />
          </h2>
          <span className="muted small">
            {inv.source === 'peppol' ? 'Peppol' : 'pdf'} · {goods ? 'Goederen' : 'Diensten'}
            {inv.invoice_date && ` · factuurdatum ${formatDate(inv.invoice_date)}`}
            {inv.due_date && ` · vervalt ${formatDate(inv.due_date)}`}
            {inv.po_num && ` · bestelbon ${inv.po_num}`}
            {inv.supplier_num && ` · leverancier ${inv.supplier_num}`}
            {inv.approver && ` · goedkeurder ${inv.approver}`}
          </span>
        </div>
        <div className="buttons">
          <Badge status={inv.status} />
          {inv.has_pdf && (
            <button className="secondary" onClick={() => api.openInvoicePdf(inv.id).catch((e) => setError(errorText(e, 'Openen mislukt')))}>
              Factuur bekijken
            </button>
          )}
        </div>
      </div>
      {inv.on_behalf_of && <p className="badge vraag">Je keurt goed in de plaats van {inv.on_behalf_of}</p>}
      {inv.can_edit && inv.source === 'pdf' && inv.has_pdf && (
        <div className="card stack" style={{ background: 'var(--surface-2)' }}>
          <div className="row spread">
            <h3 style={{ margin: 0 }}>Pdf laten lezen door de AI</h3>
            <span className="small">
              {
                {
                  '': '',
                  nieuw: 'In de wachtrij…',
                  bezig: 'De AI is aan het lezen…',
                  handmatig: 'Wacht op Claude Desktop',
                  klaar: 'Gelezen: kijk de gegevens na',
                  fout: 'Lezen mislukt',
                }[inv.ai_status]
              }{' '}
              {inv.ai_status !== 'nieuw' && inv.ai_status !== 'bezig' && inv.ai_status !== 'handmatig' && (
                <button className="link" disabled={busy} onClick={() => act(() => api.readInvoiceWithAi(inv.id))}>
                  {inv.ai_status ? 'Opnieuw laten lezen' : 'Laten lezen'}
                </button>
              )}
            </span>
          </div>
          {inv.ai_note && (
            <ul className={inv.ai_status === 'fout' ? 'error small' : 'small'} style={{ margin: 0, color: inv.ai_status === 'fout' ? undefined : 'var(--warn)' }}>
              {inv.ai_note.split('\n').map((t, i) => (
                <li key={i}>{t}</li>
              ))}
            </ul>
          )}
          {inv.ai_status === 'handmatig' && (
            <Manual
              files={[{ name: inv.pdf_name || 'factuur.pdf', download: () => api.downloadInvoicePdf(inv) }]}
              getPrompt={() => api.invoiceAiPrompt(inv.id)}
              submit={(text) => api.invoiceAiAnswer(inv.id, text)}
              onDone={saved}
            />
          )}
          {inv.status === 'niet_herkend' && inv.ai_status === 'klaar' && (
            <p className="small muted" style={{ margin: 0 }}>
              Kijk de gegevens hieronder na met de pdf. Klopt alles, stuur de factuur dan naar de goedkeurder.
            </p>
          )}
        </div>
      )}
      {inv.can_edit && <HeaderEditor key={`h${inv.id}-${inv.events.length}`} inv={inv} onSaved={saved} />}
      {inv.can_edit && inv.source === 'pdf' && <LinesEditor key={`l${inv.id}-${inv.events.length}`} inv={inv} onSaved={saved} />}
      <div style={{ overflowX: 'auto' }}>
        <table>
          <thead>
            <tr>
              {goods && <th aria-label="Vergelijking" />}
              <th>Omschrijving</th>
              {goods && <th className="num">Besteld</th>}
              {goods && <th className="num">Ontvangen</th>}
              <th className="num">Gefactureerd</th>
              {goods && <th className="num">Prijs bestelbon</th>}
              <th className="num">Prijs factuur</th>
              <th className="num">Bedrag</th>
              <th style={{ minWidth: 170 }}>Project</th>
            </tr>
          </thead>
          <tbody>
            {inv.lines_detail.map((l) => {
              const diff = l.match === 'verschil'
              return (
                <tr key={l.id} className="static" style={diff ? { background: 'var(--warn-bg)' } : undefined}>
                  {goods && (
                    <td style={{ fontWeight: 700, color: diff ? 'var(--warn)' : 'var(--ok)' }} title={l.match_note}>
                      {l.match === 'ok' ? '✓' : diff ? '!' : ''}
                    </td>
                  )}
                  <td>
                    {l.item_num && <span className="nowrap">{l.item_num} · </span>}
                    {l.description}
                    {l.po_line != null && <span className="muted small"> (lijn {l.po_line})</span>}
                    {diff && (
                      <div className="small" style={{ color: 'var(--warn)', fontWeight: 600 }}>
                        {l.match_note}
                      </div>
                    )}
                  </td>
                  {goods && <td className="num">{num(l.ordered)}</td>}
                  {goods && <td className="num">{num(l.received)}</td>}
                  <td className="num">
                    {num(l.quantity)} {l.unit && <span className="muted small">{l.unit}</span>}
                  </td>
                  {goods && <td className="num">{price(l.po_price)}</td>}
                  <td className="num">{price(l.unit_price)}</td>
                  <td className="num">{money(l.amount, inv.currency)}</td>
                  <td>
                    <input
                      aria-label={`Project lijn ${l.position}`}
                      defaultValue={l.project}
                      placeholder="Project…"
                      disabled={!inv.can_edit_project}
                      style={{ width: '100%' }}
                      onBlur={(e) => {
                        if (e.target.value !== l.project)
                          api.setInvoiceProject(inv.id, l.id, e.target.value).then(
                            () => (l.project = e.target.value),
                            (err) => setError(errorText(err, 'Project opslaan mislukt')),
                          )
                      }}
                    />
                  </td>
                </tr>
              )
            })}
            {inv.lines_detail.length === 0 && (
              <tr className="static">
                <td colSpan={9} className="muted">
                  Geen lijnen{inv.source === 'pdf' ? ': bekijk de pdf' : ''}.
                </td>
              </tr>
            )}
          </tbody>
          <tfoot>
            <tr>
              <td colSpan={goods ? 7 : 4} style={{ fontWeight: 600 }}>
                Totaal excl. btw {inv.total_incl != null && <span className="muted small">(incl. btw {money(inv.total_incl, inv.currency)})</span>}
              </td>
              <td className="num" style={{ fontWeight: 600 }}>
                {money(inv.total_excl, inv.currency)}
              </td>
              <td />
            </tr>
          </tfoot>
        </table>
      </div>
      {inv.po_num && <PurchaseOrderPanel key={`${inv.id}-${inv.po_num}`} inv={inv} />}
      {goods && diffs > 0 && inv.can_approve && (
        <p className="badge voorwaardelijk" style={{ padding: '8px 12px', borderRadius: 6 }}>
          {diffs} lijn(en) wijken af van bestelbon of ontvangst. Je kan toch goedkeuren; schrijf erbij waarom.
        </p>
      )}
      {(inv.can_approve || inv.can_release) && (
        <label>
          Opmerking {inv.can_approve && '(verplicht bij op wacht zetten of goedkeuren met verschil)'}
          <textarea value={remark} onChange={(e) => setRemark(e.target.value)} rows={2} />
        </label>
      )}
      {!inv.can_approve && inv.remark && <p className="small">Opmerking: {inv.remark}</p>}
      <div className="buttons" style={{ justifyContent: 'flex-end', flexWrap: 'wrap' }}>
        {inv.can_edit && inv.status === 'niet_herkend' && (
          <button disabled={busy || !inv.supplier_num} title={inv.supplier_num ? '' : 'Kies eerst de leverancier'} onClick={() => act(() => api.confirmInvoice(inv.id))}>
            Klopt, naar de goedkeurder
          </button>
        )}
        {inv.can_release && (
          <button className="secondary" disabled={busy} onClick={() => act(() => api.releaseInvoice(inv.id))}>
            Vrijgeven
          </button>
        )}
        {inv.can_approve && inv.status === 'te_keuren' && (
          <button className="secondary" disabled={busy} onClick={() => act(() => api.holdInvoice(inv.id, remark))}>
            Op wacht zetten
          </button>
        )}
        {inv.can_approve && inv.status === 'te_keuren' && (
          <button disabled={busy} onClick={() => act(() => api.approveInvoice(inv.id, remark))}>
            {diffs ? 'Goedkeuren met verschil' : 'Goedkeuren'}
          </button>
        )}
      </div>
      {inv.can_book && (
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault()
            act(() => api.bookInvoice(inv.id, booking))
          }}
        >
          <label>
            Boekingsnummer uit Adequat
            <input value={booking} onChange={(e) => setBooking(e.target.value)} required />
          </label>
          <button disabled={busy}>Ingeboekt</button>
        </form>
      )}
      {inv.booking_number && (
        <p className="small">
          Boekingsnummer: {inv.booking_number}
          {inv.archive_doc_id && ' · staat in het Archief (soort Factuur, afdeling Boekhouding): zoek er op artikel, omschrijving of factuurgegevens'}
        </p>
      )}
      {error && <p className="error">{error}</p>}
      <details>
        <summary className="muted small">Logboek</summary>
        <ul className="small">
          {inv.events.map((e, i) => (
            <li key={i}>
              {new Date(e.at).toLocaleString('nl-BE')} · {e.user} · {e.action}
              {e.text && `: ${e.text}`}
            </li>
          ))}
        </ul>
      </details>
    </section>
  )
}

function PurchaseOrderPanel({ inv }: { inv: api.InvoiceDetail }) {
  const [po, setPo] = useState<api.PoDetail | null>(null)
  const [error, setError] = useState('')
  const [loaded, setLoaded] = useState('')
  function load() {
    const key = `${inv.id}-${inv.po_num}`
    if (loaded === key) return
    setLoaded(key)
    setPo(null)
    setError('')
    api.invoicePurchaseOrder(inv.id).then(setPo, (err) => setError(errorText(err, 'Bestelbon laden mislukt')))
  }
  return (
    <details onToggle={(e) => (e.currentTarget as HTMLDetailsElement).open && load()}>
      <summary style={{ cursor: 'pointer', fontWeight: 600 }}>Bestelbon {inv.po_num} en ontvangsten uit Adequat</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        {error && <p className="error">{error}</p>}
        {!po && !error && <p className="muted">Laden…</p>}
        {po && (
          <>
            <p className="small" style={{ margin: 0 }}>
              {po.supplier_name} ({po.supplier_num}) · besteld op {formatDate(po.po_date)}
              {po.status && ` · fase ${po.status}`}
              {po.total != null && ` · ${money(po.total, po.currency)}`}
              {po.supplier_ref && ` · orderbevestiging ${po.supplier_ref}`}
            </p>
            <div style={{ overflowX: 'auto' }}>
              <table>
                <thead>
                  <tr>
                    <th>Lijn</th>
                    <th>Artikel</th>
                    <th className="num">Besteld</th>
                    <th className="num">Ontvangen</th>
                    <th className="num">Al gefactureerd</th>
                    <th className="num">Prijs</th>
                  </tr>
                </thead>
                <tbody>
                  {po.lines.map((l) => (
                    <tr key={l.line ?? l.item_num} className="static">
                      <td>{l.line}</td>
                      <td>
                        {l.item_num} · {l.description}
                        {l.supplier_item_num && <span className="muted small"> ({l.supplier_item_num})</span>}
                      </td>
                      <td className="num">
                        {num(l.ordered)} <span className="muted small">{l.unit}</span>
                      </td>
                      <td className="num">{num(l.received)}</td>
                      <td className="num">{num(l.invoiced)}</td>
                      <td className="num">
                        {price(l.price)}
                        {l.price_unit && l.price_unit !== l.unit && <span className="muted small"> /{l.price_unit}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <strong className="small">Ontvangsten (recepties)</strong>
            {po.receptions.length === 0 && <p className="muted small">Nog geen ontvangst geregistreerd op deze bestelbon.</p>}
            {po.receptions.map((r) => (
              <div key={r.rcp_num} className="small">
                <div>
                  <strong>Ontvangst {r.rcp_num}</strong> · {formatDate(r.rcp_date)}
                  {r.delivery_note && ` · leveringsbon ${r.delivery_note}`}
                  {r.status && ` · fase ${r.status}`}
                </div>
                <ul style={{ margin: '2px 0 6px' }}>
                  {r.lines.map((l, i) => (
                    <li key={i}>
                      lijn {l.po_line} · {l.item_num} {l.description}: {num(l.received)} {l.unit}
                      {!!l.returned && ` (retour ${num(l.returned)})`}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </>
        )}
      </div>
    </details>
  )
}

// ---------- vervanging ----------

function Substitutes({ me, isBooker }: { me: api.User; isBooker: boolean }) {
  const [rows, setRows] = useState<api.Substitute[]>([])
  const [users, setUsers] = useState<{ id: number; name: string }[]>([])
  const today = iso(new Date())
  const [form, setForm] = useState({ approver_id: me.id, substitute_id: 0, date_from: today, date_to: today })
  const [error, setError] = useState('')
  const reload = useCallback(() => {
    api.substitutes().then(setRows, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [])
  useEffect(() => {
    reload()
    api.invoiceUsers().then(setUsers, () => setUsers([]))
  }, [reload])

  async function add(e: FormEvent) {
    e.preventDefault()
    setError('')
    try {
      await api.addSubstitute(form)
      reload()
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  return (
    <section className="card stack">
      <h3 style={{ margin: 0 }}>Vervanging tijdens verlof</h3>
      <p className="muted small" style={{ margin: 0 }}>
        In die periode staan alle openstaande en nieuwe facturen van de goedkeurder ook bij de vervanger.
        {isBooker ? ' Als inboeker kan je dit voor elke goedkeurder instellen.' : ''}
      </p>
      <form className="row" onSubmit={add}>
        <label>
          Goedkeurder
          <select
            value={form.approver_id}
            disabled={!isBooker}
            onChange={(e) => setForm((f) => ({ ...f, approver_id: Number(e.target.value) }))}
          >
            {(isBooker ? users : users.filter((u) => u.id === me.id)).map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
            {!isBooker && !users.some((u) => u.id === me.id) && <option value={me.id}>{me.name}</option>}
          </select>
        </label>
        <label>
          Vervanger
          <select value={form.substitute_id} onChange={(e) => setForm((f) => ({ ...f, substitute_id: Number(e.target.value) }))} required>
            <option value={0} disabled>
              Kies…
            </option>
            {users
              .filter((u) => u.id !== form.approver_id)
              .map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name}
                </option>
              ))}
          </select>
        </label>
        <label>
          Van
          <input type="date" value={form.date_from} onChange={(e) => setForm((f) => ({ ...f, date_from: e.target.value }))} required />
        </label>
        <label>
          Tot en met
          <input type="date" value={form.date_to} onChange={(e) => setForm((f) => ({ ...f, date_to: e.target.value }))} required />
        </label>
        <button disabled={!form.substitute_id}>Opslaan</button>
      </form>
      {error && <p className="error">{error}</p>}
      {rows.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Goedkeurder</th>
              <th>Vervanger</th>
              <th>Periode</th>
              <th>Ingesteld door</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} className="static">
                <td>{s.approver}</td>
                <td>{s.substitute}</td>
                <td>
                  {formatDate(s.date_from)} – {formatDate(s.date_to)} {s.active && <span className="badge voldaan">actief</span>}
                </td>
                <td>{s.created_by}</td>
                <td className="num">
                  {s.can_edit && (
                    <button className="link" onClick={() => api.deleteSubstitute(s.id).then(reload, (err) => setError(errorText(err, 'Mislukt')))}>
                      {s.active ? 'Stoppen' : 'Verwijderen'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

// ---------- goedkeurder ----------

function List({ items, selected, onSelect }: { items: api.InvoiceSummary[]; selected: number | null; onSelect: (id: number) => void }) {
  return (
    <section className="card" style={{ padding: 0 }}>
      {items.map((x) => (
        <button
          key={x.id}
          className={`invoice-item ${selected === x.id ? 'active' : ''}`}
          onClick={() => onSelect(x.id)}
        >
          <span>
            <Title inv={x} />
          </span>
          <span className="muted small">
            {x.kind === 'goederen' ? 'Goederen' : 'Diensten'} · {money(x.total_excl, x.currency)}
            {x.po_num && ` · bestelbon ${x.po_num}`}
            {x.on_behalf_of && ` · voor ${x.on_behalf_of}`}
          </span>
          <span className="badges">
            {x.status !== 'te_keuren' && <Badge status={x.status} />}
            {x.kind === 'goederen' && x.status === 'te_keuren' &&
              (x.differences ? <span className="badge voorwaardelijk">{x.differences} verschil(len)</span> : <span className="badge voldaan">alles klopt</span>)}
          </span>
        </button>
      ))}
      {items.length === 0 && <p className="muted" style={{ padding: 16 }}>Geen facturen.</p>}
    </section>
  )
}

function Approve({ me }: { me: api.User }) {
  const [data, setData] = useState<api.MyInvoices | null>(null)
  const [selected, setSelected] = useIdSegment(2)
  const [error, setError] = useState('')
  const reload = useCallback(() => {
    api.myInvoices().then(setData, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [])
  useEffect(reload, [reload])

  return (
    <div className="stack">
      {error && <p className="error">{error}</p>}
      {data && (
        <>
          {data.replacing.length > 0 && <p className="badge vraag" style={{ padding: '6px 12px' }}>Je vervangt vandaag ook {data.replacing.join(', ')}</p>}
          {data.my_substitute && (
            <p className="muted small">
              {data.my_substitute.name} vervangt jou tot en met {formatDate(data.my_substitute.date_to)}.
            </p>
          )}
          <div className="tiles">
            <div className="tile selected">
              <span className="muted small">Te goedkeuren facturen</span>
              <strong>{data.tiles.to_approve}</strong>
            </div>
            <div className="tile">
              <span className="muted small">Met verschil</span>
              <strong style={{ color: 'var(--warn)' }}>{data.tiles.with_difference}</strong>
              <span className="muted small">aantal of prijs wijkt af</span>
            </div>
            <div className="tile">
              <span className="muted small">Op wacht</span>
              <strong style={{ color: 'var(--warn)' }}>{data.tiles.on_hold}</strong>
              <span className="muted small">niet betalen</span>
            </div>
          </div>
          <div className="columns wide-right">
            <List items={data.invoices} selected={selected} onSelect={setSelected} />
            {selected ? <InvoiceView id={selected} onChanged={reload} /> : <p className="muted">Kies een factuur.</p>}
          </div>
          {!data.is_booker && <Substitutes me={me} isBooker={false} />}
        </>
      )}
    </div>
  )
}

// ---------- inboeker ----------

function Book() {
  const [data, setData] = useState<api.InvoiceOverview | null>(null)
  const [selected, setSelected] = useIdSegment(2)
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [numbers, setNumbers] = useState<Record<number, string>>({})
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const reload = useCallback(() => {
    api.invoiceOverview('', search).then(setData, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [search])
  useEffect(reload, [reload])

  async function run(fn: () => Promise<unknown>, done = '') {
    setBusy(true)
    setError('')
    setMsg('')
    try {
      await fn()
      if (done) setMsg(done)
      reload()
    } catch (err) {
      setError(errorText(err, 'Mislukt'))
    } finally {
      setBusy(false)
    }
  }

  const row = (x: api.InvoiceSummary, extra: React.ReactNode) => (
    <tr key={x.id} className={selected === x.id ? 'active' : ''} onClick={() => setSelected(x.id)}>
      <td>
        <Title inv={x} />
        {x.on_behalf_of && <div className="muted small">voor {x.on_behalf_of}</div>}
      </td>
      <td>{x.kind === 'goederen' ? 'Goederen' : 'Diensten'}{x.differences > 0 && <span className="badge voorwaardelijk"> met verschil</span>}</td>
      <td className="num">{money(x.total_excl, x.currency)}</td>
      {extra}
    </tr>
  )

  return (
    <div className="stack">
      {data && (
        <div className="tiles">
          <div className="tile selected">
            <span className="muted small">Klaar om in te boeken</span>
            <strong>{data.tiles.to_book}</strong>
            <span className="muted small">{money(data.tiles.to_book_amount)}</span>
          </div>
          <div className="tile">
            <span className="muted small">Wacht op goedkeuring</span>
            <strong>{data.tiles.waiting}</strong>
            {data.tiles.no_approver > 0 && <span className="error small">{data.tiles.no_approver} zonder goedkeurder</span>}
          </div>
          <div className="tile">
            <span className="muted small">Op wacht</span>
            <strong style={{ color: 'var(--warn)' }}>{data.tiles.on_hold}</strong>
          </div>
          <div className="tile">
            <span className="muted small">Niet herkend</span>
            <strong style={{ color: 'var(--err)' }}>{data.tiles.unrecognised}</strong>
            <span className="muted small">aanvullen</span>
          </div>
        </div>
      )}
      <div className="row spread">
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault()
            setSearch(query)
          }}
        >
          <input aria-label="Zoeken" placeholder="Zoek factuur, leverancier, bestelbon of boekingsnummer" value={query} onChange={(e) => setQuery(e.target.value)} style={{ minWidth: 320 }} />
          <button className="secondary">Zoeken</button>
          {search && (
            <button type="button" className="link" onClick={() => { setQuery(''); setSearch('') }}>
              Wissen
            </button>
          )}
        </form>
        <div className="buttons">
          <label className="upload">
            Factuur opladen (XML of pdf)
            <input
              type="file"
              accept=".xml,.pdf"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0]
                e.target.value = ''
                if (f) run(async () => setSelected((await api.uploadInvoice(f)).id), 'Factuur toegevoegd')
              }}
            />
          </label>
          <button className="secondary" disabled={busy || !data?.mailbox.configured} onClick={() => run(async () => setMsg((await api.fetchInvoiceMailbox()).result))}>
            Mailbox nu lezen
          </button>
        </div>
      </div>
      {data && (
        <p className="muted small" style={{ margin: 0 }}>
          {data.mailbox.configured
            ? `Mailbox: ${data.mailbox.last_run ? `laatst gelezen ${new Date(data.mailbox.last_run).toLocaleString('nl-BE')}` : 'nog niet gelezen'}${data.mailbox.last_result ? ` · ${data.mailbox.last_result}` : ''}`
            : 'De facturenmailbox is nog niet ingesteld (zie de installatiehandleiding). Facturen kan je wel opladen.'}
          {data.mailbox.last_error && <span className="error"> · {data.mailbox.last_error}</span>}
        </p>
      )}
      {msg && <p className="small">{msg}</p>}
      {error && <p className="error">{error}</p>}
      <div className="columns">
        <div className="stack">
          {data?.results && (
            <section className="card">
              <h3>Zoekresultaat</h3>
              <table>
                <tbody>{data.results.map((x) => row(x, <td><Badge status={x.status} /> {x.booking_number}</td>))}</tbody>
              </table>
            </section>
          )}
          <section className="card">
            <h3>Klaar om in te boeken</h3>
            <table>
              <thead>
                <tr>
                  <th>Factuur</th>
                  <th>Type</th>
                  <th className="num">Excl. btw</th>
                  <th>Goedgekeurd</th>
                  <th>Boekingsnummer</th>
                </tr>
              </thead>
              <tbody>
                {data?.to_book.map((x) =>
                  row(
                    x,
                    <>
                      <td className="small">
                        {x.approved_by}
                        {x.remark && <div className="muted">{x.remark}</div>}
                      </td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <form
                          className="row"
                          style={{ gap: 4, flexWrap: 'nowrap' }}
                          onSubmit={(e) => {
                            e.preventDefault()
                            run(() => api.bookInvoice(x.id, numbers[x.id] ?? ''), 'Ingeboekt')
                          }}
                        >
                          <input
                            aria-label={`Boekingsnummer ${x.invoice_number}`}
                            value={numbers[x.id] ?? ''}
                            onChange={(e) => setNumbers((n) => ({ ...n, [x.id]: e.target.value }))}
                            required
                            style={{ width: 120 }}
                          />
                          <button disabled={busy}>Ingeboekt</button>
                        </form>
                      </td>
                    </>,
                  ),
                )}
              </tbody>
            </table>
            {data?.to_book.length === 0 && <p className="muted">Niets om in te boeken.</p>}
          </section>
          <section className="card">
            <h3>Op wacht</h3>
            <table>
              <tbody>
                {data?.on_hold.map((x) =>
                  row(
                    x,
                    <td className="small">
                      {x.hold_by}: “{x.remark}”{' '}
                      <button
                        className="link"
                        onClick={(e) => {
                          e.stopPropagation()
                          run(() => api.releaseInvoice(x.id), 'Vrijgegeven')
                        }}
                      >
                        Vrijgeven
                      </button>
                    </td>,
                  ),
                )}
              </tbody>
            </table>
            {data?.on_hold.length === 0 && <p className="muted">Geen.</p>}
          </section>
          <section className="card">
            <h3>Niet herkend: aanvullen</h3>
            <table>
              <tbody>
                {data?.unrecognised.map((x) =>
                  row(x, <td className="small muted">{x.mail_from} {x.mail_subject && `· ${x.mail_subject}`}</td>),
                )}
              </tbody>
            </table>
            {data?.unrecognised.length === 0 && <p className="muted">Geen.</p>}
          </section>
          <section className="card">
            <h3>Wacht op goedkeuring</h3>
            <table>
              <tbody>
                {data?.waiting_per_approver.map((w) => (
                  <tr key={w.approver} className="static">
                    <td>{w.approver}</td>
                    <td className="num">{w.count}</td>
                  </tr>
                ))}
                {!!data?.tiles.no_approver && (
                  <tr className="static">
                    <td>
                      Geen goedkeurder ingesteld <span className="badge niet_voldaan">kies er een bij Instellingen</span>
                    </td>
                    <td className="num">{data.tiles.no_approver}</td>
                  </tr>
                )}
              </tbody>
            </table>
          </section>
        </div>
        {selected ? <InvoiceView id={selected} onChanged={reload} /> : <p className="muted">Klik een factuur om ze te openen.</p>}
      </div>
    </div>
  )
}

// ---------- instellingen ----------

function SupplierRow({
  s,
  users,
  onSaved,
}: {
  s: { supplier_num: string; supplier_name: string; kind?: api.InvoiceKind; approver_id?: number | null; booker_id?: number | null }
  users: { id: number; name: string }[]
  onSaved: () => void
}) {
  const [kind, setKind] = useState<api.InvoiceKind>(s.kind ?? 'auto')
  const [approver, setApprover] = useState<number | null>(s.approver_id ?? null)
  const [booker, setBooker] = useState<number | null>(s.booker_id ?? null)
  const [error, setError] = useState('')
  const dirty = kind !== (s.kind ?? 'auto') || approver !== (s.approver_id ?? null) || booker !== (s.booker_id ?? null) || s.kind === undefined
  const pick = (value: number | null, set: (v: number | null) => void, label: string, missing = false) => (
    <select aria-label={label} value={value ?? ''} onChange={(e) => set(e.target.value ? Number(e.target.value) : null)} style={missing ? { borderColor: 'var(--err)' } : undefined}>
      <option value="">— kies —</option>
      {users.map((u) => (
        <option key={u.id} value={u.id}>
          {u.name}
        </option>
      ))}
    </select>
  )
  return (
    <tr className="static">
      <td>
        {s.supplier_name} <span className="muted small">{s.supplier_num}</span>
      </td>
      <td>
        <select aria-label="Type" value={kind} onChange={(e) => setKind(e.target.value as api.InvoiceKind)}>
          {Object.entries(KIND).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </td>
      <td>{pick(approver, setApprover, 'Goedkeurder', !approver)}</td>
      <td>{pick(booker, setBooker, 'Inboeker')}</td>
      <td className="nowrap">
        {dirty && (
          <button
            onClick={() =>
              api
                .saveInvoiceSupplier(s.supplier_num, { supplier_name: s.supplier_name, kind, approver_id: approver, booker_id: booker })
                .then(onSaved, (err) => setError(errorText(err, 'Opslaan mislukt')))
            }
          >
            Opslaan
          </button>
        )}
        {s.kind !== undefined && (
          <button className="link" onClick={() => api.deleteInvoiceSupplier(s.supplier_num).then(onSaved, (err) => setError(errorText(err, 'Mislukt')))}>
            Verwijderen
          </button>
        )}
        {error && <div className="error small">{error}</div>}
      </td>
    </tr>
  )
}

function Settings({ me }: { me: api.User }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.invoiceSupplierSettings>> | null>(null)
  const [users, setUsers] = useState<{ id: number; name: string }[]>([])
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<api.SupplierSummary[]>([])
  const [adding, setAdding] = useState<{ supplier_num: string; supplier_name: string }[]>([])
  const [error, setError] = useState('')
  const reload = useCallback(() => {
    setAdding([])
    api.invoiceSupplierSettings().then(setData, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [])
  useEffect(() => {
    reload()
    api.invoiceUsers().then(setUsers, () => setUsers([]))
  }, [reload])

  const known = new Set(data?.suppliers.map((s) => s.supplier_num))
  const newRows = [...(data?.without_setting ?? []), ...adding].filter((s, i, all) => !known.has(s.supplier_num) && all.findIndex((x) => x.supplier_num === s.supplier_num) === i)

  return (
    <div className="stack">
      <section className="card stack">
        <h3 style={{ margin: 0 }}>Leveranciers</h3>
        <p className="muted small" style={{ margin: 0 }}>
          Per leverancier: wie de facturen goedkeurt en inboekt, en of het goederen (vergelijken met bestelbon en ontvangst) of diensten zijn.
          Een collega verschijnt hier nadat die één keer aangemeld heeft.
        </p>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault()
            api.invoiceErpSuppliers(query).then(setFound, (err) => setError(errorText(err, 'Zoeken mislukt')))
          }}
        >
          <input aria-label="Leverancier zoeken" placeholder="Leverancier toevoegen: naam of nummer in Adequat" value={query} onChange={(e) => setQuery(e.target.value)} style={{ minWidth: 300 }} />
          <button className="secondary">Zoeken</button>
          {found.length > 0 && (
            <select
              aria-label="Gevonden leveranciers"
              defaultValue=""
              onChange={(e) => {
                const s = found.find((x) => x.supplier_num === e.target.value)
                if (s) setAdding((a) => [...a, { supplier_num: s.supplier_num, supplier_name: s.name }])
              }}
            >
              <option value="">Kies…</option>
              {found.map((s) => (
                <option key={s.supplier_num} value={s.supplier_num}>
                  {s.name} ({s.supplier_num})
                </option>
              ))}
            </select>
          )}
        </form>
        {error && <p className="error">{error}</p>}
        <div style={{ overflowX: 'auto' }}>
          <table>
            <thead>
              <tr>
                <th>Leverancier</th>
                <th>Type factuur</th>
                <th>Goedkeurder</th>
                <th>Inboeker</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {newRows.map((s) => (
                <SupplierRow key={`n${s.supplier_num}`} s={s} users={users} onSaved={reload} />
              ))}
              {data?.suppliers.map((s) => (
                <SupplierRow key={`${s.supplier_num}-${s.kind}-${s.approver_id}-${s.booker_id}`} s={s} users={users} onSaved={reload} />
              ))}
            </tbody>
          </table>
        </div>
        {newRows.length > 0 && <p className="small error">Leveranciers bovenaan hebben facturen maar nog geen goedkeurder.</p>}
      </section>
      <Substitutes me={me} isBooker />
    </div>
  )
}

export default function Invoices({ me, features }: { me: api.User; features: api.Features }) {
  const booker = !!features.afd_boekhouding
  const allowed = [...(features.facturen ? ['goedkeuren'] : []), ...(booker ? ['inboeken', 'instellingen'] : [])]
  const [segment, setTab] = useSegment(1)
  const tab = allowed.includes(segment) ? segment : allowed[0]
  useEffect(() => {
    if (tab && segment !== tab) setTab(tab, true)
  }, [segment, tab, setTab])
  return (
    <div className="stack">
      <div className="row spread">
        <h2 style={{ margin: 0 }}>Facturen</h2>
        <div className="buttons">
          {features.facturen && (
            <button className={tab === 'goedkeuren' ? '' : 'secondary'} onClick={() => setTab('goedkeuren')}>
              Goedkeuren
            </button>
          )}
          {booker && (
            <button className={tab === 'inboeken' ? '' : 'secondary'} onClick={() => setTab('inboeken')}>
              Inboeken
            </button>
          )}
          {booker && (
            <button className={tab === 'instellingen' ? '' : 'secondary'} onClick={() => setTab('instellingen')}>
              Instellingen
            </button>
          )}
        </div>
      </div>
      {tab === 'goedkeuren' && features.facturen && <Approve me={me} />}
      {tab === 'inboeken' && booker && <Book />}
      {tab === 'instellingen' && booker && <Settings me={me} />}
    </div>
  )
}
