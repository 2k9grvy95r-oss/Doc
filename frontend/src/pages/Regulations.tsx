import { useCallback, useEffect, useState, type FormEvent } from 'react'
import * as api from '../api'
import Manual from './Manual'
import { errorText, STATUS_LABEL, usePolling } from './util'

const SEVERITIES: api.Severity[] = ['kritiek', 'hoog', 'beperkt']

function RequirementRow({ req, onSaved }: { req: api.Requirement; onSaved: (r: api.Requirement) => void }) {
  const [editing, setEditing] = useState(false)
  const [severity, setSeverity] = useState<api.Severity>(req.severity)
  const [note, setNote] = useState(req.severity_note)
  const [error, setError] = useState('')

  async function save() {
    setError('')
    try {
      onSaved(await api.updateRequirement(req.id, severity, note))
      setEditing(false)
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  return (
    <tr className="static">
      <td className="nowrap">{req.code}</td>
      <td>
        <strong>{req.title}</strong>
        <div>{req.text}</div>
        {req.citation && <blockquote>{req.citation}</blockquote>}
      </td>
      <td className="nowrap">
        {editing ? (
          <div className="stack">
            <select value={severity} onChange={(e) => setSeverity(e.target.value as api.Severity)}>
              {SEVERITIES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
            <textarea placeholder="Waarom pas je dit aan?" value={note} onChange={(e) => setNote(e.target.value)} />
            {error && <p className="error">{error}</p>}
            <div className="buttons">
              <button onClick={save}>Opslaan</button>
              <button className="link" onClick={() => setEditing(false)}>
                Annuleren
              </button>
            </div>
          </div>
        ) : (
          <>
            <span className={`badge ${req.severity}`}>{req.severity}</span>
            {req.severity !== req.ai_severity && <div className="muted">AI: {req.ai_severity}</div>}
            {req.severity_note && <div className="muted">{req.severity_note}</div>}
            <div>
              <button className="link" onClick={() => setEditing(true)}>
                Aanpassen
              </button>
            </div>
          </>
        )}
      </td>
    </tr>
  )
}

function RegulationView({ id, onChanged }: { id: number; onChanged: () => void }) {
  const [reg, setReg] = useState<api.RegulationDetail | null>(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    api.getRegulation(id).then(setReg, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [id])
  useEffect(load, [load])
  usePolling(!!reg && (reg.status === 'nieuw' || reg.status === 'bezig'), load)

  if (!reg) return error ? <p className="error">{error}</p> : null

  async function update(data: Partial<api.Regulation>) {
    try {
      setReg(await api.updateRegulation(id, data))
      onChanged()
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    }
  }

  return (
    <section className="card">
      <h2>{reg.name}</h2>
      <p className="muted">
        {reg.reference && `${reg.reference} · `}<button className="link" onClick={() => api.openRegulationFile(reg)}>{reg.filename}</button> ·{' '}
        opgeladen door {reg.uploaded_by}
      </p>
      <div className="row">
        <label>
          Van toepassing vanaf
          <input type="date" value={reg.applies_from ?? ''} onChange={(e) => update({ applies_from: e.target.value || null })} />
        </label>
        <label>
          Einde overgangsperiode
          <input type="date" value={reg.transition_end ?? ''} onChange={(e) => update({ transition_end: e.target.value || null })} />
        </label>
        <span className={`badge state`}>{reg.state}</span>
      </div>
      {error && <p className="error">{error}</p>}
      <p>
        <strong>{STATUS_LABEL[reg.status]}</strong>
        {reg.error && <span className="error"> {reg.error}</span>}{' '}
        {(reg.status === 'klaar' || reg.status === 'fout' || reg.status === 'handmatig') && (
          <button className="link" onClick={() => api.reextractRegulation(id).then(load)}>
            Opnieuw laten lezen
          </button>
        )}
      </p>
      {reg.status === 'handmatig' && (
        <Manual
          files={[{ name: reg.filename, download: () => api.downloadRegulationFile(reg) }]}
          getPrompt={() => api.regulationManualPrompt(id)}
          submit={(text) => api.regulationManualResult(id, text)}
          onDone={(r) => {
            setReg(r)
            onChanged()
          }}
        />
      )}
      <table>
        <thead>
          <tr>
            <th>Artikel</th>
            <th>Eis</th>
            <th>Ernst</th>
          </tr>
        </thead>
        <tbody>
          {reg.requirements.map((r) => (
            <RequirementRow
              key={r.id}
              req={r}
              onSaved={(saved) => setReg({ ...reg, requirements: reg.requirements.map((x) => (x.id === saved.id ? saved : x)) })}
            />
          ))}
        </tbody>
      </table>
      <p>
        <button className="link" onClick={() => update({ archived: !reg.archived })}>
          {reg.archived ? 'Terugzetten uit archief' : 'Archiveren'}
        </button>
      </p>
    </section>
  )
}

export default function Regulations() {
  const [list, setList] = useState<api.Regulation[]>([])
  const [archived, setArchived] = useState(false)
  const [selected, setSelected] = useState<number | null>(null)
  const [name, setName] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [from, setFrom] = useState('')
  const [until, setUntil] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    api.listRegulations(archived).then(setList, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [archived])
  useEffect(load, [load])
  usePolling(list.some((r) => r.status === 'nieuw' || r.status === 'bezig'), load)

  async function upload(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    setBusy(true)
    setError('')
    try {
      const reg = await api.uploadRegulation(name, file, from, until)
      setName('')
      setFile(null)
      setFrom('')
      setUntil('')
      load()
      setSelected(reg.id)
    } catch (err) {
      setError(errorText(err, 'Opladen mislukt'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="columns wide-right">
      <div className="stack">
        <section className="card">
          <h2>Regelgevingen</h2>
          <label className="check">
            <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Archief tonen
          </label>
          <table>
            <tbody>
              {list.map((r) => (
                <tr key={r.id} className={selected === r.id ? 'active' : ''} onClick={() => setSelected(r.id)}>
                  <td>
                    {r.name}
                    <div className="muted">{r.reference}</div>
                  </td>
                  <td className="nowrap">
                    <span className="badge state">{r.state}</span>
                    <div className="muted">
                      {r.status === 'klaar' ? `${r.requirement_count} eisen` : STATUS_LABEL[r.status]}
                    </div>
                  </td>
                </tr>
              ))}
              {list.length === 0 && (
                <tr className="static">
                  <td className="muted">Nog geen regelgevingen.</td>
                </tr>
              )}
            </tbody>
          </table>
        </section>
        <form className="card stack" onSubmit={upload}>
          <h3>Regelgeving opladen</h3>
          <label>
            Naam
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="bv. Kunststoffen 10/2011" required />
          </label>
          <label>
            Bestand (PDF of Word)
            <input type="file" accept=".pdf,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required />
          </label>
          <div className="row">
            <label>
              Van toepassing vanaf
              <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
            </label>
            <label>
              Einde overgang
              <input type="date" value={until} onChange={(e) => setUntil(e.target.value)} />
            </label>
          </div>
          {error && <p className="error">{error}</p>}
          <button disabled={busy || !file}>{busy ? 'Bezig…' : 'Opladen en laten lezen'}</button>
          <p className="muted">De AI haalt de eisen eruit; dat duurt enkele minuten.</p>
        </form>
      </div>
      {selected && <RegulationView key={selected} id={selected} onChanged={load} />}
    </div>
  )
}
