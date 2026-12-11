import { useEffect, useState, type FormEvent } from 'react'
import * as api from './api'
import Dossiers from './pages/Dossiers'
import Regulations from './pages/Regulations'
import Templates from './pages/Templates'
import Admin from './pages/Admin'
import Archive from './pages/Archive'
import Planning from './pages/Planning'
import Dashboard from './pages/Dashboard'
import Deliveries from './pages/Deliveries'
import Invoices from './pages/Invoices'

function Login({ onLogin }: { onLogin: (u: api.User) => void }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [ad, setAd] = useState<{ ad: boolean; domain: string } | null>(null)
  useEffect(() => {
    api.authConfig().then(setAd, () => setAd(null))
  }, [])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api.login(email, password)
      onLogin(await api.me())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Aanmelden mislukt')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card login" onSubmit={submit}>
      <h1>ACE Portaal</h1>
      <label>
        {ad?.ad ? 'Windows-gebruikersnaam of e-mailadres' : 'E-mailadres'}
        <input value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" autoFocus required />
      </label>
      <label>
        Wachtwoord
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
      </label>
      {error && <p className="error">{error}</p>}
      <button disabled={busy}>{busy ? 'Bezig…' : 'Aanmelden'}</button>
    </form>
  )
}

export type Page = 'dashboard' | 'facturen' | 'planning' | 'leveringen' | 'archive' | 'dossiers' | 'regulations' | 'templates' | 'admin'
const PAGES: { key: Page; label: string; feature?: api.FeatureKey[] }[] = [
  { key: 'dashboard', label: 'Dashboard', feature: ['dashboard'] },
  { key: 'facturen', label: 'Facturen', feature: ['facturen', 'afd_boekhouding'] },
  { key: 'planning', label: 'Productieplanning', feature: ['afd_productieplanning'] },
  { key: 'leveringen', label: 'Leveringen', feature: ['afd_magazijn'] },
  { key: 'archive', label: 'Archief', feature: ['archief'] },
  { key: 'dossiers', label: 'Dossiers', feature: ['dossiers'] },
  { key: 'regulations', label: 'Regelgeving', feature: ['regelgeving'] },
  { key: 'templates', label: 'Sjablonen', feature: ['sjablonen'] },
  { key: 'admin', label: 'Beheer' },
]

export default function App() {
  const [user, setUser] = useState<api.User | null>(null)
  const [checking, setChecking] = useState(!!api.getToken())
  const [page, setPage] = useState<Page>('dashboard')
  const [features, setFeatures] = useState<api.Features | null>(null)

  useEffect(() => {
    if (!user) return
    api.myFeatures().then(
      (f) => {
        setFeatures(f)
        // Begin op de eerste pagina die voor deze gebruiker aan staat.
        const first = PAGES.find((p) => (p.feature ? p.feature.some((k) => f[k]) : user.is_admin))
        setPage((current) => (PAGES.find((p) => p.key === current && (p.feature ? p.feature.some((k) => f[k]) : user.is_admin)) ? current : first?.key ?? 'dashboard'))
      },
      () => setFeatures(null),
    )
  }, [user])

  useEffect(() => {
    if (!api.getToken()) return
    api
      .me()
      .then(setUser)
      .catch(() => api.clearToken())
      .finally(() => setChecking(false))
  }, [])

  if (checking) return null
  if (!user) return <Login onLogin={setUser} />
  const visible = PAGES.filter((p) => (p.feature ? p.feature.some((k) => features?.[k]) : user.is_admin))

  return (
    <>
      <header>
        <strong>ACE Portaal</strong>
        <span>
          {user.name}
          <button
            className="link"
            onClick={() => {
              api.clearToken()
              setUser(null)
            }}
          >
            Afmelden
          </button>
        </span>
      </header>
      <nav>
        {visible.map((p) => (
          <button key={p.key} className={page === p.key ? 'active' : ''} onClick={() => setPage(p.key)}>
            {p.label}
          </button>
        ))}
      </nav>
      <main>
        {!features && <p className="muted">Laden…</p>}
        {page === 'dashboard' && features?.dashboard && <Dashboard features={features} onOpen={setPage} />}
        {page === 'facturen' && (features?.facturen || features?.afd_boekhouding) && <Invoices me={user} features={features} />}
        {page === 'planning' && features?.afd_productieplanning && <Planning />}
        {page === 'leveringen' && features?.afd_magazijn && <Deliveries />}
        {page === 'archive' && features?.archief && <Archive features={features} isAdmin={user.is_admin} />}
        {page === 'dossiers' && features?.dossiers && <Dossiers />}
        {page === 'regulations' && features?.regelgeving && <Regulations />}
        {page === 'templates' && features?.sjablonen && <Templates />}
        {page === 'admin' && user.is_admin && <Admin me={user} />}
        {features && visible.length === 0 && <p className="muted">Er staat nog geen enkele functie aan voor jou. Vraag het aan de beheerder.</p>}
      </main>
    </>
  )
}
