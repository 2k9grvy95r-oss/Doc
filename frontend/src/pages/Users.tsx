import { useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import { errorText } from './util'

export default function Users({ me }: { me: api.User }) {
  const [users, setUsers] = useState<api.User[]>([])
  const [config, setConfig] = useState<{ ad: boolean; domain: string } | null>(null)
  const [error, setError] = useState('')
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')

  useEffect(() => {
    api.listUsers().then(setUsers, (err) => setError(errorText(err, 'Laden mislukt')))
    api.authConfig().then(setConfig, () => setConfig(null))
  }, [])

  async function update(u: api.User, data: { is_admin?: boolean; is_active?: boolean }) {
    setError('')
    try {
      const saved = await api.updateUser(u.id, data)
      setUsers((all) => all.map((x) => (x.id === saved.id ? saved : x)))
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault()
    setError('')
    try {
      const u = await api.createUser(email, name, password)
      setUsers((all) => [...all, u])
      setEmail('')
      setName('')
      setPassword('')
    } catch (err) {
      setError(errorText(err, 'Aanmaken mislukt'))
    }
  }

  return (
    <div className="columns wide-right">
      <form className="card stack" onSubmit={create}>
        <h3>Aanmelden</h3>
        {config?.ad ? (
          <p>
            Collega's melden zich aan met hun Windows-gebruikersnaam en -wachtwoord ({config.domain}). Bij de eerste aanmelding
            komen ze hier vanzelf bij. Uitschakelen kan hiernaast.
          </p>
        ) : (
          <p className="muted">Aanmelden met het Windows-account (Active Directory) is nog niet ingesteld op de server.</p>
        )}
        <h3>Gebruiker zonder Windows-account</h3>
        <label>
          E-mailadres
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Naam
          <input value={name} onChange={(e) => setName(e.target.value)} required />
        </label>
        <label>
          Wachtwoord (minstens 10 tekens)
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} minLength={10} required />
        </label>
        <button>Toevoegen</button>
      </form>
      <section className="card">
        <h2>Gebruikers</h2>
        {error && <p className="error">{error}</p>}
        <table>
          <thead>
            <tr>
              <th>Naam</th>
              <th>Aanmelden met</th>
              <th>Beheerder</th>
              <th>Actief</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="static">
                <td>
                  {u.name}
                  <div className="muted small">{u.email}</div>
                </td>
                <td>{u.auth_source === 'ad' ? `Windows (${u.username})` : 'E-mail + wachtwoord'}</td>
                <td>
                  <input type="checkbox" checked={u.is_admin} disabled={u.id === me.id} onChange={(e) => update(u, { is_admin: e.target.checked })} />
                </td>
                <td>
                  <input type="checkbox" checked={u.is_active} disabled={u.id === me.id} onChange={(e) => update(u, { is_active: e.target.checked })} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}
