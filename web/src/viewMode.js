// "Ver como professor": quem é coordenação e também professor cadastrado pode
// alternar para a visão exata do professor. A escolha fica só no navegador.

const VIEW_KEY = 'classly.viewAsTeacher'

export function canViewAsTeacher(user) {
  return user?.role === 'COORDINATOR' && Boolean(user.teacherId)
}

// Usuário usado pelas telas: com o modo ligado, o perfil exibido é TEACHER.
export function effectiveUser(user, viewAsTeacher) {
  return canViewAsTeacher(user) && viewAsTeacher ? { ...user, role: 'TEACHER' } : user
}

export function loadViewAsTeacher() {
  try {
    return localStorage.getItem(VIEW_KEY) === '1'
  } catch {
    return false
  }
}

export function saveViewAsTeacher(value) {
  try {
    if (value) localStorage.setItem(VIEW_KEY, '1')
    else localStorage.removeItem(VIEW_KEY)
  } catch {
    // Sem armazenamento local: o modo vale só até recarregar a página.
  }
}
