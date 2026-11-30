// Conexão com o Google Calendar pelo Google Identity Services (fluxo de código).
// O código é trocado no backend por uma autorização de longo prazo, que permite
// sincronizar a agenda sozinho de hora em hora.

const SCRIPT_URL = 'https://accounts.google.com/gsi/client'
const SCOPE = 'https://www.googleapis.com/auth/calendar.readonly'

let loading = null

function loadScript() {
  if (window.google?.accounts?.oauth2) return Promise.resolve()
  loading ||= new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = SCRIPT_URL
    script.async = true
    script.onload = resolve
    script.onerror = () => {
      loading = null
      reject(new Error('Não foi possível carregar o login do Google.'))
    }
    document.head.appendChild(script)
  })
  return loading
}

export async function requestCalendarCode(clientId) {
  await loadScript()
  return new Promise((resolve, reject) => {
    const client = window.google.accounts.oauth2.initCodeClient({
      client_id: clientId,
      scope: SCOPE,
      ux_mode: 'popup',
      // Garante a autorização de longo prazo mesmo se a conta já tiver autorizado antes.
      prompt: 'consent',
      callback: (response) =>
        response.error || !response.code
          ? reject(new Error('A leitura da agenda não foi autorizada.'))
          : resolve(response.code),
      error_callback: () => reject(new Error('A autorização do Google foi cancelada.')),
    })
    client.requestCode()
  })
}
