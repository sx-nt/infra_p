// Janelas de confirmação e de pergunta do próprio Classly, no lugar de
// window.confirm/window.prompt. Uso: `await confirmDialog({...})` devolve
// true/false; `await promptDialog({...})` devolve o texto ou null.
import { useEffect, useRef, useState } from 'react'

let show = null

function open(options) {
  if (!show) return Promise.resolve(options.input ? null : false)
  return new Promise((resolve) => show({ ...options, resolve }))
}

export function confirmDialog({ title, message, confirmLabel = 'Confirmar', danger = false }) {
  return open({ title, message, confirmLabel, danger })
}

export function promptDialog({ title, message, label, confirmLabel = 'Confirmar', placeholder = '' }) {
  return open({ title, message, label, confirmLabel, placeholder, input: true })
}

export function DialogHost() {
  const [dialog, setDialog] = useState(null)
  const [value, setValue] = useState('')
  const ref = useRef(null)
  const inputRef = useRef(null)

  useEffect(() => {
    show = (options) => {
      setValue('')
      setDialog(options)
    }
    return () => {
      show = null
    }
  }, [])

  useEffect(() => {
    if (!dialog) return
    ref.current?.showModal?.()
    ;(inputRef.current || ref.current?.querySelector('button.primary'))?.focus()
  }, [dialog])

  if (!dialog) return null

  const close = (result) => {
    ref.current?.close?.()
    setDialog(null)
    dialog.resolve(result)
  }
  const cancel = () => close(dialog.input ? null : false)
  const submit = (event) => {
    event.preventDefault()
    if (dialog.input && !value.trim()) return
    close(dialog.input ? value.trim() : true)
  }

  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-labelledby="dialog-title"
      onCancel={(event) => {
        event.preventDefault()
        cancel()
      }}
    >
      <form onSubmit={submit}>
        <h3 id="dialog-title">{dialog.title}</h3>
        {dialog.message && <p className="muted">{dialog.message}</p>}
        {dialog.input && (
          <label className="field">
            <span>{dialog.label}</span>
            <textarea
              ref={inputRef}
              rows={3}
              required
              placeholder={dialog.placeholder}
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
          </label>
        )}
        <div className="actions dialog-actions">
          <button type="button" onClick={cancel}>Cancelar</button>
          <button
            type="submit"
            className={dialog.danger ? 'primary danger-fill' : 'primary'}
            disabled={dialog.input && !value.trim()}
          >
            {dialog.confirmLabel}
          </button>
        </div>
      </form>
    </dialog>
  )
}
