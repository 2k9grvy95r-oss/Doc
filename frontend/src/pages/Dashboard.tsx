import { useEffect, useState } from 'react'
import * as api from '../api'
import type { Page } from '../App'
import { errorText } from './util'

function csv(rows: string[][]): string {
  return rows.map((r) => r.map((c) => `"${c.replace(/"/g, '""')}"`).join(';')).join('\r\n')
}

function GroupItems({ group, onClose }: { group: api.GroupCount; onClose: () => void }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.itemsWithoutDoc>> | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api.itemsWithoutDoc(group.code).then(setData, (err) => setError(errorText(err, 'Laden mislukt')))
  }, [group.code])

  function exportCsv() {
    if (!data) return
    const body = csv([['Artikel', 'Omschrijving', 'Artikelgroep'], ...data.items.map((i) => [i.item_num, i.description, group.code])])
    const url = URL.createObjectURL(new Blob(['﻿' + body], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `Zonder DoC - ${group.code || 'zonder groep'}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section className="card stack">
      <div className="row spread">
        <h2>
          {group.name || group.code || 'Zonder artikelgroep'} · zonder DoC
        </h2>
        <div className="buttons">
          <button className="secondary" onClick={exportCsv} disabled={!data}>
            Exporteren (Excel)
          </button>
          <button className="link" onClick={onClose}>
            Sluiten
          </button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      {!data && !error && <p className="muted">Laden…</p>}
      {data && (
        <div className="picker-list tall">
          <table>
            <thead>
              <tr>
                <th>Artikel</th>
                <th>Omschrijving</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((i) => (
                <tr key={i.item_num} className="static">
                  <td className="nowrap">{i.item_num}</td>
                  <td>{i.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted small">Zet een artikel in een dossier bij Dossiers (kies de leverancier en vink het artikel aan).</p>
    </section>
  )
}

export default function Dashboard({ features, onOpen }: { features: api.Features; onOpen: (p: Page) => void }) {
  const [tiles, setTiles] = useState<api.DashboardTiles | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState<api.GroupCount | null>(null)
  const [toApprove, setToApprove] = useState<number | null>(null)
  useEffect(() => {
    if (features.facturen) api.invoiceCounter().then((c) => setToApprove(c.to_approve), () => setToApprove(null))
  }, [features.facturen])

  async function load(refresh = false) {
    setBusy(true)
    setError('')
    try {
      setTiles(await api.getDashboard(refresh))
    } catch (err) {
      setError(errorText(err, 'Laden mislukt'))
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => {
    load()
  }, [])

  const z = tiles?.zonder_doc
  const zOk = z && !('error' in z) ? z : null
  const max = zOk ? Math.max(1, ...zOk.groups.map((g) => g.total)) : 1

  return (
    <div className="stack dash">
      <div className="row spread">
        <h2 className="dash-title">Dashboard</h2>
        <span className="muted small">
          {zOk && `ERP gelezen om ${new Date(zOk.loaded_at).toLocaleTimeString('nl-BE', { hour: '2-digit', minute: '2-digit' })} · `}
          <button className="link small" onClick={() => load(true)} disabled={busy}>
            {busy ? 'Bezig…' : 'Vernieuwen'}
          </button>
        </span>
      </div>
      {error && <p className="error">{error}</p>}
      {!tiles && !error && <p className="muted">Laden… (de eerste keer leest de app alle artikels uit het ERP)</p>}
      <div className="tiles">
        {!!toApprove && (
          <button className="tile" onClick={() => onOpen('facturen')}>
            <span className="muted small">Te goedkeuren facturen</span>
            <span className="big">{toApprove}</span>
            <span className="muted small">klik om te openen</span>
          </button>
        )}
        {zOk && (
          <div className="tile">
            <span className="muted small">Artikels zonder DoC</span>
            <span className="big red">{zOk.without.toLocaleString('nl-BE')}</span>
            <span className="muted small">van {zOk.total.toLocaleString('nl-BE')} artikels</span>
          </div>
        )}
        {tiles?.vragen && (
          <button className="tile" onClick={() => onOpen('dossiers')}>
            <span className="muted small">Open vragen</span>
            <span className="big">{tiles.vragen.open}</span>
            <span className="muted small">in {tiles.vragen.dossiers} dossiers</span>
          </button>
        )}
        {tiles?.regelgeving && (
          <button className="tile" onClick={() => onOpen('regelgeving')}>
            <span className="muted small">Regelgeving in overgang</span>
            <span className="big">{tiles.regelgeving.in_overgang}</span>
            <span className="muted small">{tiles.regelgeving.namen.join(', ') || 'geen'}</span>
          </button>
        )}
      </div>
      {z && 'error' in z && <p className="error">Artikels zonder DoC: {z.error}</p>}
      {features.zonder_doc && zOk && (
        <div className="dash-grid">
          <section className="card">
            <h3>Artikels zonder DoC per artikelgroep</h3>
            <table className="groups">
              <thead>
                <tr>
                  <th>Artikelgroep</th>
                  <th className="num">Zonder DoC</th>
                  <th className="num">Totaal</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {zOk.groups.map((g) => (
                  <tr key={g.code} className={open?.code === g.code ? 'active' : ''} onClick={() => setOpen(g)}>
                    <td>
                      {g.name || g.code || <span className="muted">Zonder artikelgroep</span>}
                      {g.name && <span className="muted small"> {g.code}</span>}
                    </td>
                    <td className="num">{g.without.toLocaleString('nl-BE')}</td>
                    <td className="num">{g.total.toLocaleString('nl-BE')}</td>
                    <td className="barcell">
                      <div className="bar" style={{ width: `${(g.total / max) * 100}%` }}>
                        <span style={{ width: `${(g.without / g.total) * 100}%` }} />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="muted small">
              Een artikel heeft een DoC als het in een dossier zit met een leveranciers-DoC. Rood is het deel zonder DoC. Klik een
              groep voor de artikels.
            </p>
          </section>
          {open && <GroupItems key={open.code} group={open} onClose={() => setOpen(null)} />}
        </div>
      )}
    </div>
  )
}
