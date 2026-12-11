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
import Icon, { type IconName } from './Icon'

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
      <h1>
        <span className="app-logo-mark">ACE</span> Portaal
      </h1>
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
const PAGES: { key: Page; label: string; icon: IconName; feature?: api.FeatureKey[] }[] = [
  { key: 'dashboard', icon: 'dashboard', label: 'Dashboard', feature: ['dashboard'] },
  { key: 'facturen', icon: 'facturen', label: 'Facturen', feature: ['facturen', 'afd_boekhouding'] },
  { key: 'planning', icon: 'planning', label: 'Productieplanning', feature: ['afd_productieplanning'] },
  { key: 'leveringen', icon: 'leveringen', label: 'Leveringen', feature: ['afd_magazijn'] },
  { key: 'archive', icon: 'archief', label: 'Archief', feature: ['archief'] },
  { key: 'dossiers', icon: 'dossiers', label: 'Dossiers', feature: ['dossiers'] },
  { key: 'regulations', icon: 'regelgeving', label: 'Regelgeving', feature: ['regelgeving'] },
  { key: 'templates', icon: 'sjablonen', label: 'Sjablonen', feature: ['sjablonen'] },
  { key: 'admin', icon: 'beheer', label: 'Beheer' },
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

  const initials = user.name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join('')
  const current = PAGES.find((p) => p.key === page)

  return (
    <div className="app">
      <aside className="app-side">
        <div className="app-logo">
          <span className="app-logo-mark">ACE</span> Portaal
        </div>
        <nav className="app-nav" aria-label="Hoofdmenu">
          {visible.map((p) => (
            <button key={p.key} className={page === p.key ? 'active' : ''} aria-current={page === p.key ? 'page' : undefined} onClick={() => setPage(p.key)}>
              <Icon name={p.icon} /> {p.label}
            </button>
          ))}
        </nav>
        <div className="app-user">
          <span className="avatar" aria-hidden="true">
            {initials}
          </span>
          <span className="who">{user.name}</span>
          <button
            className="link"
            aria-label="Afmelden"
            title="Afmelden"
            onClick={() => {
              api.clearToken()
              setUser(null)
            }}
          >
            <Icon name="afmelden" />
          </button>
        </div>
      </aside>
      <div className="app-body">
        <div className="app-top">
          <span className="crumbs">Portaal / {current?.label ?? ''}</span>
        </div>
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
      </div>
    </div>
  )
}
