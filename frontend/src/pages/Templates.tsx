import { useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import TemplateEditor from './TemplateEditor'
import { errorText } from './util'

const LANGUAGE_NAMES: Record<api.Language, string> = { nl: 'Nederlands', fr: 'Frans', en: 'Engels' }

export default function Templates() {
  const [sets, setSets] = useState<api.TemplateSet[]>([])
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<number | null>(null)
  const [name, setName] = useState('')
  const [copyFrom, setCopyFrom] = useState<string>('')
  const [busy, setBusy] = useState(false)

  const load = () => api.listTemplates().then(setSets, (err) => setError(errorText(err, 'Laden mislukt')))
  useEffect(() => {
    load()
  }, [])

  async function run<T>(action: () => Promise<T>, fallback: string) {
    setError('')
    setBusy(true)
    try {
      await action()
      await load()
    } catch (err) {
      setError(errorText(err, fallback))
    } finally {
      setBusy(false)
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault()
    await run(async () => {
      const s = await api.createTemplate(name.trim(), copyFrom ? Number(copyFrom) : null)
      setName('')
      setEditing(s.id)
    }, 'Aanmaken mislukt')
  }

  function rename(s: api.TemplateSet) {
    const next = window.prompt('Nieuwe naam voor het sjabloon', s.name)?.trim()
    if (next && next !== s.name) run(() => api.updateTemplate(s.id, { name: next }), 'Hernoemen mislukt')
  }

  function remove(s: api.TemplateSet) {
    if (window.confirm(`Sjabloon "${s.name}" verwijderen?`)) run(() => api.deleteTemplate(s.id), 'Verwijderen mislukt')
  }

  const current = sets.find((s) => s.id === editing)
  if (editing !== null && current) {
    return (
      <TemplateEditor
        set={current}
        onClose={() => {
          setEditing(null)
          load()
        }}
        onChanged={load}
      />
    )
  }

  return (
    <section className="card stack">
      <h2>Sjablonen</h2>
      <p className="muted">
        Een sjabloon heeft een naam en een Word-bestand per taal. Ontwerp het met de sjabloonmaker, of laad een Word-bestand op
        dat je zelf in Word aangepast hebt. Bij het maken van een DoC kies je welk sjabloon je gebruikt.
      </p>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr>
            <th>Naam</th>
            {api.LANGUAGES.map((l) => (
              <th key={l}>{LANGUAGE_NAMES[l]}</th>
            ))}
            <th />
          </tr>
        </thead>
        <tbody>
          {sets.map((s) => (
            <tr key={s.id} className="static">
              <td>
                <strong>{s.name}</strong> {s.is_default && <span className="badge voldaan">standaard</span>}
                <div className="muted">
                  {s.updated_by && `${s.updated_by}, `}
                  {new Date(s.updated_at).toLocaleString('nl-BE')}
                </div>
              </td>
              {api.LANGUAGES.map((lang) => {
                const t = s.files.find((f) => f.language === lang)
                return (
                  <td key={lang}>
                    {t ? (
                      <button className="link small" onClick={() => api.downloadTemplate(t)}>
                        {t.filename}
                      </button>
                    ) : (
                      <span className="muted small">Nog niet in gebruik genomen</span>
                    )}
                    {t && t.unknown.length > 0 && (
                      <div className="error">Onbekende velden: {t.unknown.join(', ')}</div>
                    )}
                    <div>
                      <label className="inline small">
                        Word opladen
                        <input
                          type="file"
                          accept=".docx"
                          hidden
                          disabled={busy}
                          onChange={(e) => {
                            const file = e.target.files?.[0]
                            e.target.value = ''
                            if (file) run(() => api.uploadTemplate(s.id, lang, file), 'Opladen mislukt')
                          }}
                        />
                      </label>
                    </div>
                  </td>
                )
              })}
              <td>
                <div className="buttons wrap">
                  <button onClick={() => setEditing(s.id)}>Ontwerpen</button>
                  <button className="link" onClick={() => rename(s)}>
                    Hernoemen
                  </button>
                  {!s.is_default && (
                    <>
                      <button className="link" onClick={() => run(() => api.updateTemplate(s.id, { is_default: true }), 'Mislukt')}>
                        Standaard maken
                      </button>
                      <button className="link" onClick={() => remove(s)}>
                        Verwijderen
                      </button>
                    </>
                  )}
                </div>
              </td>
            </tr>
          ))}
          {sets.length === 0 && (
            <tr className="static">
              <td colSpan={5} className="muted">
                Nog geen sjablonen. Maak er hieronder een; het begint van het huidige ACE-ontwerp.
              </td>
            </tr>
          )}
        </tbody>
      </table>
      <form className="row" onSubmit={create}>
        <label>
          Nieuw sjabloon
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Naam, bv. ACE DoC klant X" required />
        </label>
        <label>
          Begin van
          <select value={copyFrom} onChange={(e) => setCopyFrom(e.target.value)}>
            <option value="">Het ACE-ontwerp</option>
            {sets.map((s) => (
              <option key={s.id} value={s.id}>
                Kopie van {s.name}
              </option>
            ))}
          </select>
        </label>
        <button disabled={busy}>Aanmaken</button>
      </form>
    </section>
  )
}
