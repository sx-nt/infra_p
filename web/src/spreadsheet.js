// Planilha de importação: abas, colunas, modelo para download e leitura do arquivo enviado.

export const SHEETS = [
  {
    key: 'teachers',
    title: 'Professores',
    columns: [
      { key: 'name', header: 'Nome', example: 'Ana Souza' },
      { key: 'email', header: 'E-mail', example: 'ana.souza@escola.edu.br' },
    ],
  },
  {
    key: 'subjects',
    title: 'Disciplinas',
    columns: [
      { key: 'code', header: 'Código', example: 'ISN' },
      { key: 'name', header: 'Nome', example: 'Infraestrutura de Serviços na Nuvem' },
      { key: 'weeklyHours', header: 'Carga semanal (h)', example: 4 },
    ],
  },
  {
    key: 'classes',
    title: 'Turmas',
    columns: [
      { key: 'code', header: 'Código da turma', example: 'ENG.06' },
      { key: 'term', header: 'Período letivo', example: '2026.2' },
      { key: 'subjectCode', header: 'Código da disciplina', example: 'ISN' },
    ],
  },
  {
    key: 'qualifications',
    title: 'Habilitações',
    columns: [
      { key: 'teacherEmail', header: 'E-mail do professor', example: 'ana.souza@escola.edu.br' },
      { key: 'subjectCode', header: 'Código da disciplina', example: 'ISN' },
      { key: 'enabled', header: 'Habilitado (sim/não)', example: 'sim' },
    ],
  },
]

const INSTRUCTIONS = [
  'Como preencher',
  'Preencha uma linha por registro em cada aba, sem mudar os títulos da primeira linha. Apague as linhas de exemplo.',
  'Professores: o e-mail é o mesmo usado no login e identifica o professor (se já existir, o nome é atualizado).',
  'Disciplinas: o código identifica a disciplina (se já existir, nome e carga semanal são atualizados).',
  'Turmas: uma linha por disciplina da turma. O mesmo código no mesmo período é a mesma turma de alunos.',
  'Habilitações: professor e disciplina precisam existir no Classly ou nesta planilha. Habilitado vazio conta como sim.',
  'Abas sem linhas são ignoradas. Se houver qualquer erro, nada é importado e o Classly mostra a aba e a linha.',
]

const normalize = (text) =>
  String(text ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\(.*?\)/g, '')
    .replace(/[^a-z0-9]/gi, '')
    .toLowerCase()

/** Abas do modelo no formato do write-excel-file. */
export function modelSheets() {
  const sheets = SHEETS.map(({ title, columns }) => ({
    sheet: title,
    stickyRowsCount: 1,
    columns: columns.map(() => ({ width: 32 })),
    data: [
      columns.map((c) => ({ value: c.header, fontWeight: 'bold' })),
      columns.map((c) => ({ value: c.example, type: typeof c.example === 'number' ? Number : String })),
    ],
  }))
  return [
    ...sheets,
    { sheet: 'Instruções', columns: [{ width: 110 }], data: INSTRUCTIONS.map((text, i) => [{ value: text, ...(i === 0 && { fontWeight: 'bold' }) }]) },
  ]
}

const isEmpty = (value) => value === null || value === undefined || String(value).trim() === ''

/**
 * Converte as abas lidas pelo read-excel-file ([{ sheet, data }]) no corpo de POST /import.
 * Linhas vazias são ignoradas; cada linha leva o número dela na planilha.
 */
export function parseWorkbook(workbook) {
  const body = {}
  const problems = []
  for (const { key, title, columns } of SHEETS) {
    const found = workbook.find((s) => normalize(s.sheet) === normalize(title))
    body[key] = []
    if (!found || !found.data.length) continue
    const headers = found.data[0].map(normalize)
    const positions = columns.map((c) => headers.indexOf(normalize(c.header)))
    const missing = columns.filter((_, i) => positions[i] < 0).map((c) => c.header)
    if (missing.length) {
      problems.push(`Aba ${title}: faltam as colunas ${missing.join(', ')}.`)
      continue
    }
    found.data.slice(1).forEach((cells, index) => {
      const values = positions.map((p) => cells[p])
      if (values.every(isEmpty)) return
      const row = { row: index + 2 }
      columns.forEach((c, i) => {
        const value = values[i]
        row[c.key] = value instanceof Date ? value.toISOString().slice(0, 10) : isEmpty(value) ? '' : value
      })
      body[key].push(row)
    })
  }
  const total = SHEETS.reduce((sum, { key }) => sum + body[key].length, 0)
  if (!problems.length && total === 0) {
    problems.push('Nenhuma linha encontrada. Use as abas Professores, Disciplinas, Turmas e Habilitações do modelo.')
  }
  return { body, problems }
}
