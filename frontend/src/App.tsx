import { useEffect, useState, type FormEvent } from 'react'
import * as api from './api'
import Dossiers from './pages/Dossiers'
import Regulations from './pages/Regulations'
import Templates from './pages/Templates'
import Users from './pages/Users'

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
      <h1>DoC-app</h1>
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

function Articles() {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<api.ArticleSummary[]>([])
  const [selected, setSelected] = useState<api.ArticleDetail | null>(null)
  const [error, setError] = useState('')

  async function search(e: FormEvent) {
    e.preventDefault()
    setError('')
    setSelected(null)
    try {
      setResults(await api.searchArticles(query))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Zoeken mislukt')
    }
  }

  async function open(itemNum: string) {
    setError('')
    try {
      setSelected(await api.getArticle(itemNum))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Artikel laden mislukt')
    }
  }

  return (
    <div className="columns">
      <section className="card">
        <h2>Artikels uit het ERP</h2>
        <form className="search" onSubmit={search}>
          <input placeholder="Artikelnummer of omschrijving" value={query} onChange={(e) => setQuery(e.target.value)} />
          <button>Zoeken</button>
        </form>
        {error && <p className="error">{error}</p>}
        <table>
          <thead>
            <tr>
              <th>Artikel</th>
              <th>Omschrijving</th>
            </tr>
          </thead>
          <tbody>
            {results.map((a) => (
              <tr key={a.item_num} onClick={() => open(a.item_num)} className={selected?.item_num === a.item_num ? 'active' : ''}>
                <td>{a.item_num}</td>
                <td>{a.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {selected && (
        <section className="card">
          <h2>{selected.item_num}</h2>
          <p>{selected.description}</p>
          {selected.description2 && <p className="muted">{selected.description2}</p>}
          <dl>
            <dt>Groepen</dt>
            <dd>{selected.groups.filter(Boolean).join(' / ') || '–'}</dd>
            <dt>Eenheid</dt>
            <dd>{selected.stock_unit || '–'}</dd>
            <dt>Gewicht</dt>
            <dd>{selected.weight ?? '–'}</dd>
            <dt>Land van oorsprong</dt>
            <dd>{selected.origin_country || '–'}</dd>
            <dt>EAN</dt>
            <dd>{selected.ean_codes.join(', ') || '–'}</dd>
            <dt>Verpakking</dt>
            <dd>
              {selected.packaging
                ? `${selected.packaging.quantity ?? '?'} ${selected.stock_unit} / ${selected.packaging.unit}`
                : '–'}
            </dd>
          </dl>
          <h3>DoC in Word</h3>
          <div className="buttons">
            {api.LANGUAGES.map((lang) => (
              <button
                key={lang}
                onClick={() =>
                  api.downloadProductfiche(selected.item_num, lang).catch((err) =>
                    setError(err instanceof Error ? err.message : 'Maken mislukt'),
                  )
                }
              >
                {lang.toUpperCase()}
              </button>
            ))}
          </div>
          <p className="muted">
            Het productdeel komt uit het ERP. Velden tussen [haken] komen later uit de leveranciers-DoC.
          </p>
          <h3>Specificaties</h3>
          <table>
            <tbody>
              {selected.specifications.map((s) => (
                <tr key={s.spec_id}>
                  <td>{s.name || s.spec_id}</td>
                  <td>{s.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState<api.User | null>(null)
  const [checking, setChecking] = useState(!!api.getToken())
  const [page, setPage] = useState<'dossiers' | 'regulations' | 'articles' | 'templates' | 'users'>('dossiers')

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

  return (
    <>
      <header>
        <strong>DoC-app</strong>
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
        <button className={page === 'dossiers' ? 'active' : ''} onClick={() => setPage('dossiers')}>
          Dossiers
        </button>
        <button className={page === 'regulations' ? 'active' : ''} onClick={() => setPage('regulations')}>
          Regelgeving
        </button>
        <button className={page === 'articles' ? 'active' : ''} onClick={() => setPage('articles')}>
          Artikels
        </button>
        <button className={page === 'templates' ? 'active' : ''} onClick={() => setPage('templates')}>
          Sjablonen
        </button>
        {user.is_admin && (
          <button className={page === 'users' ? 'active' : ''} onClick={() => setPage('users')}>
            Gebruikers
          </button>
        )}
      </nav>
      <main>
        {page === 'dossiers' && <Dossiers />}
        {page === 'regulations' && <Regulations />}
        {page === 'articles' && <Articles />}
        {page === 'templates' && <Templates />}
        {page === 'users' && user.is_admin && <Users me={user} />}
      </main>
    </>
  )
}
