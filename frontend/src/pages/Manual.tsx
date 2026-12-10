import { useRef, useState } from 'react'
import { errorText } from './util'

/**
 * Zonder API-sleutel: de opdracht kopiëren naar Claude Desktop (met de bestanden erbij)
 * en het antwoord hier terug plakken.
 */
export default function Manual<T>({
  files,
  getPrompt,
  submit,
  onDone,
}: {
  files: { name: string; download: () => void }[]
  getPrompt: () => Promise<{ prompt: string }>
  submit: (text: string) => Promise<T>
  onDone: (result: T) => void
}) {
  const [prompt, setPrompt] = useState('')
  const [answer, setAnswer] = useState('')
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const area = useRef<HTMLTextAreaElement>(null)

  async function copy() {
    setError('')
    try {
      const p = prompt || (await getPrompt()).prompt
      setPrompt(p)
      try {
        await navigator.clipboard.writeText(p)
      } catch {
        // Zonder https kan de browser het klembord niet altijd gebruiken: selecteer en kopieer zo.
        await new Promise((r) => setTimeout(r, 0))
        area.current?.select()
        document.execCommand('copy')
      }
      setCopied(true)
    } catch (err) {
      setError(errorText(err, 'Opdracht ophalen mislukt'))
    }
  }

  async function save() {
    setBusy(true)
    setError('')
    try {
      onDone(await submit(answer))
      setAnswer('')
    } catch (err) {
      setError(errorText(err, 'Opslaan mislukt'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="manual">
      <strong>Via Claude Desktop</strong>
      <ol>
        {files.length > 0 && (
          <li>
            Download {files.length > 1 ? 'de bestanden' : 'het bestand'}:{' '}
            {files.map((f) => (
              <button key={f.name} className="link" onClick={f.download}>
                {f.name}
              </button>
            ))}
          </li>
        )}
        <li>
          <button className="secondary" onClick={copy}>
            {copied ? 'Gekopieerd ✓' : 'Kopieer de opdracht'}
          </button>
          {prompt && <textarea ref={area} className="prompt" value={prompt} readOnly />}
        </li>
        <li>Open een nieuw gesprek in Claude Desktop{files.length > 0 ? ', sleep de bestanden erin' : ''} en plak de opdracht.</li>
        <li>
          Kopieer het volledige antwoord van Claude en plak het hier:
          <textarea value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="{ ... }" />
        </li>
      </ol>
      {error && <p className="error">{error}</p>}
      <button onClick={save} disabled={busy || !answer.trim()}>
        {busy ? 'Bezig…' : 'Antwoord opslaan'}
      </button>
    </div>
  )
}
