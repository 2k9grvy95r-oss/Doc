import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import * as api from './api'
import { DICTS, LANGS, fill, initialLang, locale, type Key, type Lang } from './i18n'

const err = (e: unknown) => (e instanceof Error ? e.message : String(e))

function useLang() {
  const [lang, setLangState] = useState<Lang>(initialLang)
  const setLang = (l: Lang) => {
    setLangState(l)
    try {
      localStorage.setItem('ace-leverancier-taal', l)
    } catch {
      /* geen opslag */
    }
  }
  useEffect(() => {
    document.documentElement.lang = lang
  }, [lang])
  const t = useCallback((k: Key) => DICTS[lang][k], [lang])
  return { lang, setLang, t }
}
type T = (k: Key) => string

function Header({ t, lang, setLang, who, onLogout }: { t: T; lang: Lang; setLang: (l: Lang) => void; who?: string; onLogout?: () => void }) {
  return (
    <header className="sp-header">
      <div className="sp-brand">
        <div className="sp-logo">ACE</div>
        <div>
          <div className="sp-title">{t('title')}</div>
          <div className="sp-sub">{t('sub')}</div>
        </div>
      </div>
      <div className="sp-right">
        {who && <span>{who}</span>}
        <span className="sp-langs">
          {LANGS.map((l) => (
            <button key={l} className={l === lang ? 'on' : ''} onClick={() => setLang(l)} aria-pressed={l === lang}>
              {l.toUpperCase()}
            </button>
          ))}
        </span>
        {onLogout && (
          <button className="sp-link" onClick={onLogout}>
            {t('logout')}
          </button>
        )}
      </div>
    </header>
  )
}

function Login({ t, onDone }: { t: T; onDone: (m: api.Me) => void }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api.login(email, password)
      onDone(await api.me())
    } catch (x) {
      setError(err(x))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="sp-card sp-narrow" onSubmit={submit}>
      <h1>{t('login')}</h1>
      <label>
        {t('email')}
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" autoFocus required />
      </label>
      <label>
        {t('password')}
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
      </label>
      {error && <p className="sp-error">{error}</p>}
      <button className="sp-primary" disabled={busy}>
        {busy ? t('busy') : t('login')}
      </button>
    </form>
  )
}

function NewPassword({ t, onDone }: { t: T; onDone: (m: api.Me) => void }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    if (next !== repeat) return setError(t('pwMismatch'))
    try {
      onDone(await api.changePassword(current, next))
    } catch (x) {
      setError(err(x))
    }
  }
  return (
    <form className="sp-card sp-narrow" onSubmit={submit}>
      <h1>{t('newPwTitle')}</h1>
      <p className="sp-muted">{t('newPwText')}</p>
      <label>
        {t('currentPw')}
        <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
      </label>
      <label>
        {t('newPw')}
        <input type="password" minLength={10} value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" required />
      </label>
      <label>
        {t('repeatPw')}
        <input type="password" minLength={10} value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" required />
      </label>
      {error && <p className="sp-error">{error}</p>}
      <button className="sp-primary">{t('save')}</button>
    </form>
  )
}

function Counter({ label, hint, value, onChange, t }: { label: string; hint: string; value: number; onChange: (n: number) => void; t: T }) {
  return (
    <div className="sp-counter">
      <div>
        <div className="sp-strong">{label}</div>
        <div className="sp-muted sp-small">{hint}</div>
      </div>
      <div className="sp-counter-ctl">
        <button type="button" aria-label={`${t('less')} ${label}`} onClick={() => onChange(Math.max(0, value - 1))}>
          −
        </button>
        <input type="number" min={0} value={value} aria-label={label} onChange={(e) => onChange(Math.max(0, Number(e.target.value) || 0))} />
        <button type="button" aria-label={`${t('more')} ${label}`} onClick={() => onChange(value + 1)}>
          +
        </button>
      </div>
    </div>
  )
}

function Booking({ t, lang, me }: { t: T; lang: Lang; me: api.Me }) {
  const [orders, setOrders] = useState<api.Order[] | null>(null)
  const [days, setDays] = useState<api.Day[]>([])
  const [mine, setMine] = useState<api.Delivery[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [pallets, setPallets] = useState(0)
  const [containers, setContainers] = useState(0)
  const [carrier, setCarrier] = useState('')
  const [plate, setPlate] = useState('')
  const [remark, setRemark] = useState('')
  const [day, setDay] = useState('')
  const [offer, setOffer] = useState<api.SlotOffer | null>(null)
  const [slot, setSlot] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<api.Delivery | null>(null)

  const fmtDay = useCallback(
    (iso: string, long = false) => {
      const [y, m, d] = iso.split('-').map(Number)
      return new Date(y, m - 1, d).toLocaleDateString(locale(lang), long ? { weekday: 'long', day: 'numeric', month: 'long' } : { weekday: 'short', day: 'numeric', month: 'numeric' })
    },
    [lang],
  )

  const reload = useCallback(() => {
    api.orders().then(setOrders, (x) => setError(err(x)))
    api.deliveries().then(setMine, () => undefined)
  }, [])
  useEffect(() => {
    reload()
    api.days().then((d) => {
      setDays(d)
      setDay((cur) => cur || d.find((x) => !x.closed)?.day || '')
    }, (x) => setError(err(x)))
  }, [reload])

  useEffect(() => {
    if (!day) return
    setSlot('')
    api.slots(day, pallets, containers).then(setOffer, (x) => setError(err(x)))
  }, [day, pallets, containers])

  const chosen = offer?.slots.find((s) => s.start === slot && s.available) ?? null
  const ready = selected.length > 0 && pallets + containers > 0 && !!chosen

  async function confirm() {
    if (!ready || !chosen) return
    setBusy(true)
    setError('')
    try {
      const d = await api.book({ day, start: chosen.start, pallets, containers, po_nums: selected, carrier, plate, remark })
      setDone(d)
      reload()
    } catch (x) {
      setError(err(x))
      api.slots(day, pallets, containers).then(setOffer, () => undefined)
    } finally {
      setBusy(false)
    }
  }

  async function cancel(d: api.Delivery) {
    if (!window.confirm(`${t('cancelAsk')}\n${d.reference} · ${fmtDay(d.day)} ${d.start}`)) return
    try {
      await api.cancel(d.id)
      reload()
      if (day) api.slots(day, pallets, containers).then(setOffer, () => undefined)
    } catch (x) {
      setError(err(x))
    }
  }

  function restart() {
    setDone(null)
    setSelected([])
    setSlot('')
    setPallets(0)
    setContainers(0)
    setRemark('')
    setPlate('')
  }

  const upcoming = useMemo(() => mine.filter((d) => d.status !== 'geannuleerd'), [mine])
  const loadText = `${pallets} pal · ${containers} cont.`

  return (
    <div className="sp-layout">
      <main className="sp-main">
        {done ? (
          <section className="sp-card sp-done">
            <div className="sp-check" aria-hidden="true">
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#15803d" strokeWidth="2.5">
                <path d="M5 12l5 5 9-10" />
              </svg>
            </div>
            <h1>{t('confirmed')}</h1>
            <p className="sp-big">{fill(t('confirmedText'), { ref: done.reference, day: fmtDay(done.day, true), time: done.start, gate: done.gate })}</p>
            <p className="sp-muted">
              {done.pallets} pal · {done.containers} cont. · {t('po')} {done.po_nums.join(', ')}. {t('driver')}
            </p>
            <div>
              <button className="sp-primary" onClick={restart}>
                {t('another')}
              </button>
            </div>
          </section>
        ) : (
          <>
            <section className="sp-card">
              <div className="sp-head">
                <h2>{t('step1')}</h2>
                <span className="sp-muted sp-small">{t('step1Hint')}</span>
              </div>
              {orders === null && <p className="sp-muted">{t('busy')}</p>}
              {orders?.length === 0 && <p className="sp-muted">{t('noOrders')}</p>}
              <div className="sp-list">
                {orders?.map((o) => {
                  const on = selected.includes(o.po_num)
                  return (
                    <button
                      key={o.po_num}
                      className={`sp-po${on ? ' on' : ''}`}
                      aria-pressed={on}
                      onClick={() => setSelected(on ? selected.filter((x) => x !== o.po_num) : [...selected, o.po_num])}
                    >
                      <span className="sp-box">{on ? '✓' : ''}</span>
                      <span className="sp-po-body">
                        <span className="sp-strong">
                          {t('po')} {o.po_num}
                          {o.delivery_date && (
                            <span className="sp-muted sp-normal">
                              {' '}
                              · {t('requested')} {fmtDay(o.delivery_date)}
                            </span>
                          )}
                        </span>
                        <span className="sp-muted sp-small">
                          {o.lines
                            .map((l) => `${l.description || l.item_num}: ${(l.quantity ?? 0) - (l.delivered ?? 0)} ${l.unit} ${t('open')}`)
                            .join(' · ')}
                        </span>
                        {o.booked_in.length > 0 && (
                          <span className="sp-small sp-warn">
                            {t('alreadyBooked')} {o.booked_in.join(', ')}
                          </span>
                        )}
                      </span>
                    </button>
                  )
                })}
              </div>
            </section>

            <section className="sp-card">
              <h2>{t('step2')}</h2>
              <div className="sp-grid2">
                <Counter t={t} label={t('pallets')} hint={t('palletsHint')} value={pallets} onChange={setPallets} />
                <Counter t={t} label={t('containers')} hint={t('containersHint')} value={containers} onChange={setContainers} />
              </div>
              <div className="sp-grid2">
                <label>
                  {t('carrier')}
                  <input value={carrier} onChange={(e) => setCarrier(e.target.value)} maxLength={255} />
                </label>
                <label>
                  {t('plate')}
                  <input value={plate} onChange={(e) => setPlate(e.target.value)} maxLength={50} />
                </label>
              </div>
              <label>
                {t('remark')}
                <input value={remark} onChange={(e) => setRemark(e.target.value)} maxLength={2000} />
              </label>
            </section>

            <section className="sp-card">
              <div className="sp-head">
                <h2>{t('step3')}</h2>
                <span className="sp-muted sp-small">{t('step3Hint')}</span>
              </div>
              <div className="sp-days">
                {days.map((d) => (
                  <button
                    key={d.day}
                    className={`sp-day${d.day === day ? ' on' : ''}`}
                    disabled={!!d.closed}
                    title={d.closed ?? ''}
                    aria-pressed={d.day === day}
                    onClick={() => setDay(d.day)}
                  >
                    {fmtDay(d.day)}
                  </button>
                ))}
              </div>
              {offer?.closed && <p className="sp-muted">{offer.closed}</p>}
              {offer && !offer.closed && offer.slots.length === 0 && <p className="sp-muted">{t('noSlots')}</p>}
              <div className="sp-slots">
                {offer?.slots.map((s) => (
                  <button
                    key={s.start}
                    className={`sp-slot${s.start === slot && s.available ? ' on' : ''}`}
                    disabled={!s.available}
                    aria-pressed={s.start === slot}
                    onClick={() => setSlot(s.start)}
                  >
                    <span className="sp-slot-top">
                      <span className="sp-time">{s.start}</span>
                      <span className="sp-small">{s.gate}</span>
                    </span>
                    <span className="sp-small">
                      {s.available
                        ? fill(t('free'), { p: s.free_pallets, c: s.free_containers })
                        : s.too_soon
                          ? t('tooSoon')
                          : t('full')}
                    </span>
                  </button>
                ))}
              </div>
            </section>
          </>
        )}
      </main>

      <aside className="sp-card sp-aside">
        {!done && (
          <>
            <h2>{t('summary')}</h2>
            <dl>
              <dt>{t('po')}</dt>
              <dd>{selected.join(', ') || '–'}</dd>
              <dt>{t('load')}</dt>
              <dd>{loadText}</dd>
              <dt>{t('day')}</dt>
              <dd>{day ? fmtDay(day, true) : '–'}</dd>
              <dt>{t('slot')}</dt>
              <dd>{chosen ? `${chosen.start} · ${chosen.gate}` : '–'}</dd>
            </dl>
            <button className="sp-confirm" disabled={!ready || busy} onClick={confirm}>
              {busy ? t('busy') : t('confirm')}
            </button>
            <p className="sp-muted sp-small">{ready ? t('afterConfirm') : t('needAll')}</p>
          </>
        )}
        {error && <p className="sp-error">{error}</p>}
        <div className="sp-mine">
          <h3>{t('upcoming')}</h3>
          {upcoming.length === 0 && <p className="sp-muted sp-small">{t('none')}</p>}
          {upcoming.map((d) => (
            <div key={d.id} className="sp-mine-row">
              <span>
                <strong>{d.reference}</strong> · {fmtDay(d.day)} {d.start} · {d.gate}
                <br />
                <span className="sp-muted sp-small">
                  {d.pallets} pal · {d.containers} cont. · {t(`status_${d.status}` as Key)}
                </span>
              </span>
              {d.status === 'gepland' && (
                <button className="sp-link" onClick={() => cancel(d)}>
                  {t('cancel')}
                </button>
              )}
            </div>
          ))}
        </div>
        <p className="sp-muted sp-small">
          {me.supplier_name} · {me.email}
        </p>
      </aside>
    </div>
  )
}

export default function Portal() {
  const { lang, setLang, t } = useLang()
  const [me, setMe] = useState<api.Me | null>(null)
  const [checking, setChecking] = useState(!!api.getToken())

  useEffect(() => {
    if (!api.getToken()) return
    api
      .me()
      .then(setMe)
      .catch(() => api.clearToken())
      .finally(() => setChecking(false))
  }, [])

  if (checking) return null
  const logout = () => {
    api.clearToken()
    setMe(null)
  }
  return (
    <div className="sp">
      <Header t={t} lang={lang} setLang={setLang} who={me?.supplier_name} onLogout={me ? logout : undefined} />
      <div className="sp-wrap">
        {!me && <Login t={t} onDone={setMe} />}
        {me?.must_change_password && <NewPassword t={t} onDone={setMe} />}
        {me && !me.must_change_password && <Booking t={t} lang={lang} me={me} />}
      </div>
    </div>
  )
}
