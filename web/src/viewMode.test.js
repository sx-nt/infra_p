import { describe, expect, it } from 'vitest'
import { canViewAsTeacher, effectiveUser, loadViewAsTeacher, saveViewAsTeacher } from './viewMode.js'

const coordinatorTeacher = { userId: 'u1', role: 'COORDINATOR', teacherId: 't1' }

describe('ver como professor', () => {
  it('só vale para coordenação vinculada a um professor', () => {
    expect(canViewAsTeacher(coordinatorTeacher)).toBe(true)
    expect(canViewAsTeacher({ role: 'COORDINATOR' })).toBe(false)
    expect(canViewAsTeacher({ role: 'TEACHER', teacherId: 't1' })).toBe(false)
  })

  it('troca o perfil exibido sem perder o vínculo com o professor', () => {
    expect(effectiveUser(coordinatorTeacher, true)).toEqual({ ...coordinatorTeacher, role: 'TEACHER' })
    expect(effectiveUser(coordinatorTeacher, false)).toBe(coordinatorTeacher)
    const coordinator = { role: 'COORDINATOR' }
    expect(effectiveUser(coordinator, true)).toBe(coordinator)
  })

  it('lembra a escolha no navegador', () => {
    expect(loadViewAsTeacher()).toBe(false)
    saveViewAsTeacher(true)
    expect(loadViewAsTeacher()).toBe(true)
    saveViewAsTeacher(false)
    expect(loadViewAsTeacher()).toBe(false)
  })
})
