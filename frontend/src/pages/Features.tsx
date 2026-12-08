import { useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import { errorText } from './util'

function Toggle({ on, onChange, title }: { on: boolean; onChange: () => void; title?: string }) {
  return <button className={`toggle ${on ? 'on' : ''}`} onClick={onChange} title={title} aria-pressed={on} />
}

export default function Features() {
  const [m, setM] = useState<api.FeatureMatrix | null>(null)
  const [error, setError] = useState('')
  const [group, setGroup] = useState('')

  const load = () => api.featureMatrix().then(setM, (err) => setError(errorText(err, 'Laden mislukt')))
  useEffect(() => {
    load()
  }, [])

  async function run(action: () => Promise<unknown>) {
    setError('')
    try {
      await action()
      await load()
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  function addGroup(e: FormEvent) {
    e.preventDefault()
    const name = group.trim()
    if (!name || !m) return
    setGroup('')
    run(() => api.setGroupFeature(name, m.features[0].key, false))
  }

  if (!m) return <section className="card">{error ? <p className="error">{error}</p> : 'Laden…'}</section>

  return (
    <section className="card stack wide">
      <h2>Functies</h2>
      <p className="muted">
        Een functie staat aan voor een AD-groep. Per gebruiker kan je dat overschrijven. Wat uit staat, verdwijnt uit het menu en
        van het dashboard. Beheerders zien altijd alles. Om een functie voor één groep te houden: zet ze uit bij "Alle gebruikers"
        en aan bij die groep.
      </p>
      {error && <p className="error">{error}</p>}
      <div className="scroll-x">
        <table className="matrix">
          <thead>
            <tr>
              <th />
              {m.features.map((f) => (
                <th key={f.key}>{f.name}</th>
              ))}
              <th />
            </tr>
          </thead>
          <tbody>
            <tr className="group static">
              <td colSpan={m.features.length + 2}>AD-groepen</td>
            </tr>
            {m.groups.map((g) => (
              <tr key={g.group} className="static">
                <td>{g.label}</td>
                {m.features.map((f) => (
                  <td key={f.key}>
                    <Toggle on={g.values[f.key]} onChange={() => run(() => api.setGroupFeature(g.group, f.key, !g.values[f.key]))} />
                  </td>
                ))}
                <td>
                  {g.group !== '*' && (
                    <button className="link small" onClick={() => run(() => api.removeFeatureGroup(g.group))}>
                      Weghalen
                    </button>
                  )}
                </td>
              </tr>
            ))}
            <tr className="static">
              <td colSpan={m.features.length + 2}>
                <form className="row" onSubmit={addGroup}>
                  <input list="known-groups" placeholder="Naam van de AD-groep" value={group} onChange={(e) => setGroup(e.target.value)} />
                  <datalist id="known-groups">
                    {m.known_groups.map((g) => (
                      <option key={g} value={g} />
                    ))}
                  </datalist>
                  <button className="secondary">Groep toevoegen</button>
                </form>
              </td>
            </tr>
            <tr className="group static">
              <td colSpan={m.features.length + 2}>Gebruikers (klik om een eigen keuze te maken)</td>
            </tr>
            {m.users.map((u) => (
              <tr key={u.id} className="static">
                <td>
                  {u.name}
                  <div className="muted small">{u.is_admin ? 'Beheerder: ziet alles' : u.groups.join(', ') || 'geen AD-groepen'}</div>
                </td>
                {m.features.map((f) => {
                  const own = u.own[f.key]
                  const on = own ?? u.inherited[f.key]
                  return (
                    <td key={f.key}>
                      <Toggle
                        on={on}
                        title={u.is_admin ? 'Beheerders zien altijd alles' : undefined}
                        onChange={() => !u.is_admin && run(() => api.setUserFeature(u.id, f.key, !on))}
                      />
                      <div className="small">
                        {own === undefined ? (
                          <span className="muted">via groep</span>
                        ) : (
                          <button className="link small" title="Terug naar de instelling van de groep" onClick={() => run(() => api.setUserFeature(u.id, f.key, null))}>
                            eigen keuze ✕
                          </button>
                        )}
                      </div>
                    </td>
                  )
                })}
                <td />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        De AD-groepen van een gebruiker worden bijgewerkt telkens die zich aanmeldt. Een nieuwe functie verschijnt hier vanzelf als
        extra kolom.
      </p>
    </section>
  )
}
