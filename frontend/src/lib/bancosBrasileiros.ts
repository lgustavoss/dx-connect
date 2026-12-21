/** Bancos brasileiros (código COMPE) — lista operacional para contas de cobrança. */
export type BancoBrasileiro = { codigo: string; nome: string }

export const BANCOS_BRASIL: BancoBrasileiro[] = [
  { codigo: '001', nome: 'Banco do Brasil' },
  { codigo: '003', nome: 'Banco da Amazônia' },
  { codigo: '004', nome: 'Banco do Nordeste' },
  { codigo: '021', nome: 'Banestes' },
  { codigo: '033', nome: 'Santander' },
  { codigo: '037', nome: 'Banpará' },
  { codigo: '041', nome: 'Banrisul' },
  { codigo: '047', nome: 'Banese' },
  { codigo: '070', nome: 'BRB — Banco de Brasília' },
  { codigo: '077', nome: 'Banco Inter' },
  { codigo: '084', nome: 'Uniprime Norte do Paraná' },
  { codigo: '085', nome: 'Ailos (Cooperativa)' },
  { codigo: '089', nome: 'Credisan' },
  { codigo: '097', nome: 'Credisis' },
  { codigo: '104', nome: 'Caixa Econômica Federal' },
  { codigo: '121', nome: 'Banco Agibank' },
  { codigo: '136', nome: 'Unicred' },
  { codigo: '208', nome: 'Banco BTG Pactual' },
  { codigo: '212', nome: 'Banco Original' },
  { codigo: '218', nome: 'Banco BS2' },
  { codigo: '237', nome: 'Bradesco' },
  { codigo: '246', nome: 'Banco ABC Brasil' },
  { codigo: '260', nome: 'Nubank' },
  { codigo: '290', nome: 'PagBank (PagSeguro)' },
  { codigo: '318', nome: 'Banco BMG' },
  { codigo: '320', nome: 'Bank of China Brasil' },
  { codigo: '336', nome: 'C6 Bank' },
  { codigo: '341', nome: 'Itaú Unibanco' },
  { codigo: '348', nome: 'Banco XP' },
  { codigo: '376', nome: 'JPMorgan Chase Bank' },
  { codigo: '389', nome: 'Banco Mercantil do Brasil' },
  { codigo: '394', nome: 'Banco Bradesco Financiamentos' },
  { codigo: '399', nome: 'Kirton Bank (HSBC)' },
  { codigo: '422', nome: 'Banco Safra' },
  { codigo: '473', nome: 'Banco Caixa Geral Brasil' },
  { codigo: '477', nome: 'Citibank' },
  { codigo: '633', nome: 'Banco Rendimento' },
  { codigo: '637', nome: 'Banco Sofisa' },
  { codigo: '643', nome: 'Banco Pine' },
  { codigo: '653', nome: 'Banco Voiter' },
  { codigo: '654', nome: 'Banco Digimais' },
  { codigo: '655', nome: 'Banco Votorantim' },
  { codigo: '707', nome: 'Banco Daycoval' },
  { codigo: '745', nome: 'Citibank N.A.' },
  { codigo: '746', nome: 'Banco Modal' },
  { codigo: '747', nome: 'Banco Rabobank' },
  { codigo: '748', nome: 'Sicredi' },
  { codigo: '752', nome: 'Banco BNP Paribas Brasil' },
  { codigo: '755', nome: 'Bank of America Merrill Lynch' },
  { codigo: '756', nome: 'Sicoob' },
]

function normalizarBusca(q: string): string {
  return q
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/\s+/g, ' ')
}

export function formatarBancoLabel(b: BancoBrasileiro): string {
  return `${b.codigo} — ${b.nome}`
}

export function buscarBancos(query: string, lista: BancoBrasileiro[] = BANCOS_BRASIL): BancoBrasileiro[] {
  const q = normalizarBusca(query)
  if (!q) return lista
  const soDigitos = q.replace(/\D+/g, '')
  return lista.filter((b) => {
    const nome = normalizarBusca(b.nome)
    if (nome.includes(q)) return true
    if (soDigitos && b.codigo.includes(soDigitos)) return true
    return formatarBancoLabel(b).toLowerCase().includes(q)
  })
}

export function bancoPorCodigo(
  codigo: string | null | undefined,
  lista: BancoBrasileiro[] = BANCOS_BRASIL,
): BancoBrasileiro | null {
  const c = (codigo || '').trim().padStart(3, '0')
  if (!c || c === '000') return null
  return lista.find((b) => b.codigo === c || b.codigo === (codigo || '').trim()) ?? null
}
