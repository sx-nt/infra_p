import { useEffect, useState } from 'react'
import { api } from '../api.js'
import { Message } from '../components.jsx'
import { confirmDialog } from '../dialog.jsx'
import { requestCalendarCode } from '../google.js'
import { DAY_NAME, formatDate } from '../labels.js'

const STATUS_TEXT = {
  IMPORTED: 'virou bloqueio',
  SINGLE: 'evento único — não bloqueia',
  ALL_DAY: 'dia inteiro — não bloqueia',
}

// Cartão da agenda do Google na disponibilidade do professor.
export default function GoogleCalendar({ teacherId, clientId, onSynced }) {
  const [link, setLink] = useState(null)
  const [details, setDetails] = useState([])
  const [message, setMessage] = useState({})
  const [busy, setBusy] = useState(false)
  const path = `/teachers/${teacherId}/availability/google`

  useEffect(() => {
    api(path)
      .then((data) => {
        setLink(data)
        setDetails(data.lastDetails || [])
      })
      .catch((err) => setMessage({ error: err.message }))
  }, [path])

  const run = async (task) => {
    setBusy(true)
    setMessage({})
    try {
      await task()
    } catch (err) {
      setMessage({ error: err.message })
      if (err.status === 409) setLink((current) => ({ ...current, status: 'EXPIRED' }))
    } finally {
      setBusy(false)
    }
  }

  const sync = (body) =>
    run(async () => {
      const result = await api(path, { method: 'POST', body })
      setLink({ ...result, lastMessage: result.message })
      setDetails(result.details || [])
      setMessage({ ok: result.message })
      onSynced(result.availability)
    })

  const connect = () => run(async () => sync({ code: await requestCalendarCode(clientId) }))

  const disconnect = () =>
    run(async () => {
      if (!(await confirmDialog({
        title: 'Desconectar a agenda do Google?',
        message: 'A sincronização automática para. Os bloqueios já importados continuam até você removê-los.',
        confirmLabel: 'Desconectar',
        danger: true,
      }))) return
      setLink(await api(path, { method: 'DELETE' }))
      setDetails([])
      setMessage({ ok: 'Agenda do Google desconectada.' })
    })

  if (!link) return message.error ? <Message>{message.error}</Message> : null
  const connected = link.status === 'CONNECTED'

  return (
    <div className="card">
      <div className="schedule-head">
        <div>
          <h3>Google Calendar</h3>
          <p className="muted small">
            {connected && `Conectada · sincroniza sozinha de hora em hora · última sincronização: ${formatDate(link.lastSyncAt)}`}
            {link.status === 'EXPIRED' && 'A autorização do Google venceu. Conecte de novo para voltar a sincronizar.'}
            {link.status === 'DISCONNECTED' &&
              'Conecte sua agenda para os compromissos que se repetem toda semana virarem bloqueios automaticamente.'}
          </p>
        </div>
        <div className="actions">
          {connected ? (
            <>
              <button type="button" className="primary" disabled={busy} onClick={() => sync({})}>
                {busy ? 'Sincronizando…' : 'Sincronizar agora'}
              </button>
              <button type="button" className="danger" disabled={busy} onClick={disconnect}>Desconectar</button>
            </>
          ) : (
            <button type="button" className="primary" disabled={busy} onClick={connect}>
              {busy ? 'Conectando…' : link.status === 'EXPIRED' ? 'Reconectar Google Calendar' : 'Conectar Google Calendar'}
            </button>
          )}
        </div>
      </div>
      <Message kind="success">{message.ok}</Message>
      <Message>{message.error}</Message>
      {!message.ok && connected && link.lastMessage && <p className="small">{link.lastMessage}</p>}
      {details.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Compromisso</th><th>Quando</th><th>Situação</th></tr>
            </thead>
            <tbody>
              {details.map((d, index) => (
                <tr key={index}>
                  <td data-label="Compromisso">{d.title}</td>
                  <td data-label="Quando">{d.day ? `${DAY_NAME[d.day]} ${d.start}–${d.end}` : 'Dia inteiro'}</td>
                  <td data-label="Situação">
                    <span className={`badge ${d.status === 'IMPORTED' ? 'ok' : 'off'}`}>{STATUS_TEXT[d.status]}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
