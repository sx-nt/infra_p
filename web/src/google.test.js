import { describe, expect, it, vi } from 'vitest'
import { requestCalendarCode } from './google.js'

function stubGoogle(response) {
  const initCodeClient = vi.fn((options) => ({
    requestCode: () => options.callback(response),
  }))
  window.google = { accounts: { oauth2: { initCodeClient } } }
  return initCodeClient
}

describe('requestCalendarCode', () => {
  it('pede só leitura da agenda, com consentimento para a sincronização contínua', async () => {
    const init = stubGoogle({ code: '4/abc' })
    await expect(requestCalendarCode('client.apps.googleusercontent.com')).resolves.toBe('4/abc')
    expect(init.mock.calls[0][0]).toMatchObject({
      client_id: 'client.apps.googleusercontent.com',
      scope: 'https://www.googleapis.com/auth/calendar.readonly',
      ux_mode: 'popup',
      prompt: 'consent',
    })
  })

  it('explica quando o usuário não autoriza', async () => {
    stubGoogle({ error: 'access_denied' })
    await expect(requestCalendarCode('c')).rejects.toThrow('não foi autorizada')
  })
})
