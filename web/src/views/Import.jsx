import { useState } from 'react'
import { api } from '../api.js'
import { Field, Message } from '../components.jsx'
import { SHEETS, modelSheets, parseWorkbook } from '../spreadsheet.js'

const COUNT_LABELS = [['created', 'Novos'], ['updated', 'Atualizados'], ['unchanged', 'Sem mudança']]

function Report({ report }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Aba</th>
            {COUNT_LABELS.map(([key, label]) => <th key={key}>{label}</th>)}
          </tr>
        </thead>
        <tbody>
          {SHEETS.map(({ key, title }) => (
            <tr key={key}>
              <td>{title}</td>
              {COUNT_LABELS.map(([count]) => <td key={count}>{report[key][count]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function Import() {
  const [file, setFile] = useState(null)
  const [body, setBody] = useState(null)
  const [preview, setPreview] = useState(null)
  const [done, setDone] = useState(null)
  const [message, setMessage] = useState({})
  const [busy, setBusy] = useState(false)

  const run = async (task) => {
    setBusy(true)
    setMessage({})
    try {
      await task()
    } catch (err) {
      setMessage({ error: err.message })
    } finally {
      setBusy(false)
    }
  }

  const downloadModel = () =>
    run(async () => {
      const { default: writeXlsxFile } = await import('write-excel-file/browser')
      await writeXlsxFile(modelSheets()).toFile('classly-modelo-importacao.xlsx')
    })

  const choose = (event) => {
    const chosen = event.target.files?.[0] || null
    // Permite enviar de novo o mesmo arquivo depois de corrigir.
    event.target.value = ''
    setFile(chosen)
    setBody(null)
    setPreview(null)
    setDone(null)
    if (!chosen) return
    run(async () => {
      const { default: readXlsxFile } = await import('read-excel-file/browser')
      let workbook
      try {
        workbook = await readXlsxFile(chosen)
      } catch {
        throw new Error('Não foi possível ler o arquivo. Envie uma planilha .xlsx (pode partir do modelo).')
      }
      const parsed = parseWorkbook(workbook)
      if (parsed.problems.length) throw new Error(parsed.problems.join(' '))
      setBody(parsed.body)
      // Prévia no servidor: valida tudo e conta o que será criado ou atualizado, sem gravar.
      setPreview(await send({ ...parsed.body, dryRun: true }))
    })
  }

  // 422 traz a lista de erros por linha: mostra como prévia em vez de só a mensagem.
  const send = async (payload) => {
    try {
      return await api('/import', { method: 'POST', body: payload })
    } catch (err) {
      if (err.status === 422) return { errors: err.errors, message: err.message }
      throw err
    }
  }

  const confirm = () =>
    run(async () => {
      const result = await send(body)
      if (result.errors?.length) {
        setPreview(result)
        return
      }
      setDone(result)
      setPreview(null)
      setBody(null)
    })

  const rows = body ? SHEETS.reduce((sum, { key }) => sum + body[key].length, 0) : 0

  return (
    <section>
      <header className="section-header">
        <h2>Importar planilha</h2>
        <p className="muted">
          Cadastre de uma vez professores, disciplinas, turmas e habilitações. Baixe o modelo, preencha cada aba e envie o
          arquivo: o Classly mostra uma prévia antes de gravar. Registros que já existem são atualizados, nunca duplicados.
        </p>
      </header>

      <div className="card">
        <h3>1. Modelo</h3>
        <p className="muted">
          Abas {SHEETS.map((s) => s.title).join(', ')} com uma linha de exemplo cada, mais uma aba de instruções.
        </p>
        <button type="button" onClick={downloadModel} disabled={busy}>Baixar planilha modelo (.xlsx)</button>
      </div>

      <div className="card">
        <h3>2. Enviar</h3>
        <Field label="Planilha preenchida (.xlsx)">
          <input
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            onChange={choose}
            disabled={busy}
          />
        </Field>
        {file && <p className="muted">Arquivo: {file.name}</p>}
        {busy && <p className="muted">Processando…</p>}
        <Message>{message.error}</Message>
        <Message kind="success">{done?.message}</Message>
        {done && <Report report={done.report} />}
      </div>

      {preview && (
        <div className="card">
          <h3>3. Prévia</h3>
          {preview.errors?.length ? (
            <>
              <Message>{preview.message}</Message>
              <ul className="error-list">
                {preview.errors.map((e, i) => (
                  <li key={i}><strong>{e.sheet}, linha {e.row ?? '?'}: </strong>{e.message}</li>
                ))}
              </ul>
            </>
          ) : (
            <>
              <p>{rows} linha(s) lida(s). Nada foi gravado ainda.</p>
              <Report report={preview.report} />
              <div className="actions">
                <button type="button" className="primary" disabled={busy} onClick={confirm}>Confirmar importação</button>
              </div>
            </>
          )}
        </div>
      )}
    </section>
  )
}
