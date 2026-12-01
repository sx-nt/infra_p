import { describe, expect, it } from 'vitest'
import { SHEETS, modelSheets, parseWorkbook } from './spreadsheet.js'

describe('modelo da planilha', () => {
  it('tem uma aba por cadastro com títulos e exemplo, mais as instruções', () => {
    const sheets = modelSheets()
    expect(sheets.map((s) => s.sheet)).toEqual(['Professores', 'Disciplinas', 'Turmas', 'Habilitações', 'Instruções'])
    expect(sheets[2].data[0].map((c) => c.value)).toEqual(['Código da turma', 'Período letivo', 'Código da disciplina'])
    expect(sheets[2].data[1][1]).toEqual({ value: '2026.2', type: String })
  })

  it('lê de volta o próprio modelo', () => {
    const workbook = modelSheets().map(({ sheet, data }) => ({ sheet, data: data.map((row) => row.map((c) => c.value)) }))
    const { body, problems } = parseWorkbook(workbook)
    expect(problems).toEqual([])
    expect(body.teachers).toEqual([{ row: 2, name: 'Ana Souza', email: 'ana.souza@escola.edu.br' }])
    expect(body.classes[0]).toEqual({ row: 2, code: 'ENG.06', term: '2026.2', subjectCode: 'ISN' })
  })
})

describe('leitura da planilha', () => {
  it('aceita colunas em outra ordem, sem acento e ignora linhas vazias', () => {
    const { body, problems } = parseWorkbook([
      { sheet: 'professores', data: [['email', 'NOME'], ['b@x.com', 'Bia'], [null, null], ['c@x.com', 'Caio']] },
    ])
    expect(problems).toEqual([])
    expect(body.teachers).toEqual([
      { row: 2, email: 'b@x.com', name: 'Bia' },
      { row: 4, email: 'c@x.com', name: 'Caio' },
    ])
    expect(body.subjects).toEqual([])
  })

  it('aponta colunas que faltam e planilha vazia', () => {
    expect(parseWorkbook([{ sheet: 'Turmas', data: [['Código da turma']] }]).problems[0]).toContain(
      'faltam as colunas Período letivo, Código da disciplina',
    )
    expect(parseWorkbook([]).problems[0]).toContain('Nenhuma linha encontrada')
  })

  it('cobre as quatro abas', () => {
    expect(SHEETS.map((s) => s.key)).toEqual(['teachers', 'subjects', 'classes', 'qualifications'])
  })
})
