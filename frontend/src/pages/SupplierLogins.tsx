import { useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import { errorText, formatDate } from './util'

/** Beheer: een leverancier uit het ERP een aanmelding geven voor het leveranciersportaal. */
export default function SupplierLogins() {
  const [logins, setLogins] = useState<api.SupplierLogin[]>([])
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<api.SupplierSummary[]>([])
  const [supplier, setSupplier] = useState<api.SupplierSummary | null>(null)
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [shown, setShown] = useState<{ email: string; password: string } | null>(null)

  useEffect(() => {
    api.listSupplierLogins().then(setLogins, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [])

  async function search(e: FormEvent) {
    e.preventDefault()
    setError('')
    try {
      setFound(await api.searchErpSuppliers(query))
    } catch (err) {
      setError(errorText(err, 'Zoeken in het ERP mislukt'))
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault()
    if (!supplier) return
    setError('')
    try {
      const login = await api.createSupplierLogin(supplier.supplier_num, supplier.name, email, name)
      setLogins((all) => [...all, login])
      setShown({ email: login.email, password: login.password ?? '' })
      setEmail('')
      setName('')
    } catch (err) {
      setError(errorText(err, 'Aanmaken mislukt'))
    }
  }

  async function update(l: api.SupplierLogin, data: { is_active?: boolean; reset_password?: boolean }) {
    setError('')
    try {
      const saved = await api.updateSupplierLogin(l.id, data)
      setLogins((all) => all.map((x) => (x.id === saved.id ? saved : x)))
      if (saved.password) setShown({ email: saved.email, password: saved.password })
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  const portalUrl = `${window.location.origin}/leveren`

  return (
    <div className="columns wide-right">
      <div className="card stack">
        <h3>Leverancier toegang geven</h3>
        <p className="muted small">
          Leveranciers melden zich aan op <a href={portalUrl}>{portalUrl}</a> en zien enkel hun eigen open bestelbonnen en
          leveringen.
        </p>
        <form className="search" onSubmit={search}>
          <input placeholder="Naam of nummer in het ERP" value={query} onChange={(e) => setQuery(e.target.value)} />
          <button>Zoeken</button>
        </form>
        {found.length > 0 && (
          <div className="picker-list">
            <table>
              <tbody>
                {found.map((s) => (
                  <tr
                    key={s.supplier_num}
                    className={supplier?.supplier_num === s.supplier_num ? 'active' : ''}
                    onClick={() => setSupplier(s)}
                  >
                    <td className="nowrap">{s.supplier_num}</td>
                    <td>
                      {s.name} {s.blocked && <span className="badge niet_voldaan">geblokkeerd</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {supplier && (
          <form className="stack" onSubmit={create}>
            <p>
              <strong>{supplier.name}</strong> <span className="muted">({supplier.supplier_num})</span>
            </p>
            <label>
              E-mailadres van de contactpersoon
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </label>
            <label>
              Naam (optioneel)
              <input value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <button>Aanmelding maken</button>
          </form>
        )}
        {shown && (
          <div className="manual">
            <p>
              Wachtwoord voor <strong>{shown.email}</strong>: <code className="password">{shown.password}</code>
            </p>
            <p className="small muted">
              Dit wachtwoord wordt maar één keer getoond. Geef het door aan de leverancier; bij de eerste aanmelding kiest die
              een eigen wachtwoord.
            </p>
            <button className="secondary" onClick={() => setShown(null)}>
              Verbergen
            </button>
          </div>
        )}
        {error && <p className="error">{error}</p>}
      </div>
      <div className="card">
        <h3>Leveranciers met een aanmelding</h3>
        {logins.length === 0 ? (
          <p className="muted">Nog geen enkele leverancier heeft een aanmelding.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Leverancier</th>
                <th>E-mailadres</th>
                <th>Laatst aangemeld</th>
                <th>Actief</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {logins.map((l) => (
                <tr key={l.id} className="static">
                  <td>
                    {l.supplier_name} <span className="muted small">{l.supplier_num}</span>
                  </td>
                  <td>
                    {l.email}
                    {l.name && <div className="muted small">{l.name}</div>}
                  </td>
                  <td className="nowrap">{l.last_login ? formatDate(l.last_login) : 'nog nooit'}</td>
                  <td>
                    <input type="checkbox" checked={l.is_active} onChange={(e) => update(l, { is_active: e.target.checked })} />
                  </td>
                  <td>
                    <button className="link" onClick={() => update(l, { reset_password: true })}>
                      Nieuw wachtwoord
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
