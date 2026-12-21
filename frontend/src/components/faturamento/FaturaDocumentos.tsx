import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ApiError,
  faturamento,
  fetchFaturaAnexoBlob,
  type Faturamento,
} from '../../api/client'
import { mensagemFalhaParaToast } from '../../api/errorMessage'
import { Button } from '../ui/Button'
import { Card } from '../ui/Card'
import { Input } from '../ui/Input'
import { useToast } from '../ui/Toast'

type TipoAnexo = 'boleto' | 'nfse_pdf' | 'nfse_xml'

const TIPO_LABEL: Record<TipoAnexo, string> = {
  boleto: 'Boleto (PDF)',
  nfse_pdf: 'NFS-e (PDF)',
  nfse_xml: 'NFS-e (XML, opcional)',
}

function anexoDoTipo(fatura: Faturamento.Fatura, tipo: TipoAnexo) {
  return (fatura.anexos ?? []).find((a) => a.tipo === tipo)
}

async function baixar(faturaId: number, anexo: Faturamento.Anexo) {
  const blob = await fetchFaturaAnexoBlob(faturaId, anexo.id)
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = anexo.nome_original || `documento-${anexo.id}`
  a.click()
  URL.revokeObjectURL(url)
}

async function copiarTexto(texto: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(texto)
    return true
  } catch {
    return false
  }
}

export function FaturaDocumentos({
  fatura,
  podeEditar,
  onChanged,
  onClose,
}: {
  fatura: Faturamento.Fatura
  podeEditar: boolean
  onChanged: (fatura: Faturamento.Fatura) => void
  /** Se omitido, o painel não mostra «Fechar» (página de detalhe). */
  onClose?: () => void
}) {
  const toast = useToast()
  const [linha, setLinha] = useState(fatura.boleto_linha_digitavel ?? '')
  const [nossoNumero, setNossoNumero] = useState(fatura.boleto_nosso_numero ?? '')
  const [nfseNumero, setNfseNumero] = useState(fatura.nfse_numero ?? '')
  const [saving, setSaving] = useState(false)
  const [uploading, setUploading] = useState<TipoAnexo | null>(null)
  const [gerando, setGerando] = useState(false)
  const inputs = useRef<Partial<Record<TipoAnexo, HTMLInputElement | null>>>({})

  const aprovada = fatura.status === 'aprovada'
  const edita = podeEditar && aprovada
  const temBoleto = Boolean(anexoDoTipo(fatura, 'boleto'))
  const titulo = fatura.titulo
  const boletoGerado = Boolean(titulo?.boleto_gerado)
  const linhaTitulo = titulo?.boleto_linha_digitavel || fatura.boleto_linha_digitavel || ''
  const pixTitulo = titulo?.boleto_pix_copia_cola || ''

  async function gerarBoleto() {
    if (!titulo?.id) {
      toast.showWarning('Esta fatura ainda não tem título a receber.')
      return
    }
    setGerando(true)
    try {
      const atualTitulo = await faturamento.gerarBoleto(titulo.id)
      const atualizada = await faturamento.obterFatura(fatura.id)
      onChanged(atualizada)
      setLinha(atualTitulo.boleto_linha_digitavel || atualizada.boleto_linha_digitavel || '')
      toast.showSuccess('Boleto gerado e PDF anexado à fatura.')
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível gerar o boleto.'))
    } finally {
      setGerando(false)
    }
  }

  async function salvarDados() {
    setSaving(true)
    try {
      const atualizada = await faturamento.atualizarDocumentos(fatura.id, {
        boleto_linha_digitavel: linha,
        boleto_nosso_numero: nossoNumero,
        nfse_numero: fatura.emite_nfse ? nfseNumero : '',
      })
      onChanged(atualizada)
      toast.showSuccess('Dados do boleto e da nota salvos.')
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível salvar os dados.'))
    } finally {
      setSaving(false)
    }
  }

  async function enviar(tipo: TipoAnexo, file: File) {
    setUploading(tipo)
    try {
      const atualizada = await faturamento.enviarAnexo(fatura.id, file, tipo)
      onChanged(atualizada)
      toast.showSuccess('Arquivo gravado.')
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível enviar o arquivo.'))
    } finally {
      setUploading(null)
    }
  }

  async function baixarAnexo(anexo: Faturamento.Anexo) {
    try {
      await baixar(fatura.id, anexo)
    } catch (err) {
      const msg =
        err instanceof ApiError && err.status === 404
          ? 'Arquivo não está no servidor. Envie de novo.'
          : mensagemFalhaParaToast(err, 'Não foi possível baixar o arquivo.')
      toast.showWarning(msg)
    }
  }

  async function remover(anexo: Faturamento.Anexo) {
    setUploading(anexo.tipo as TipoAnexo)
    try {
      const atualizada = await faturamento.removerAnexo(fatura.id, anexo.id)
      onChanged(atualizada)
      toast.showSuccess('Arquivo removido.')
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível remover o arquivo.'))
    } finally {
      setUploading(null)
    }
  }

  const tipos: TipoAnexo[] = fatura.emite_nfse ? ['boleto', 'nfse_pdf', 'nfse_xml'] : ['boleto']

  const clienteLabel =
    fatura.razao_social ||
    fatura.empresa_nome ||
    (fatura.contrato_id != null
      ? `Contrato #${fatura.contrato_id}`
      : fatura.empresa_id != null
        ? `Empresa #${fatura.empresa_id}`
        : '—')

  return (
    <Card className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-slate-800 dark:text-slate-100">
            {onClose ? `Documentos — ${clienteLabel}` : 'Boleto e NFS-e'}
          </p>
          {onClose ? (
            <p className="mt-1 text-xs text-slate-500">
              Competência {fatura.competencia}
              {fatura.empresa_id ? (
                <>
                  {' · '}
                  <Link
                    className="text-sky-700 hover:underline dark:text-sky-300"
                    to={`/empresas/${fatura.empresa_id}`}
                  >
                    Abrir empresa
                  </Link>
                </>
              ) : null}
            </p>
          ) : (
            <p className="mt-1 text-xs text-slate-500">
              Passo 3 — gere ou anexe o boleto{fatura.emite_nfse ? ' e a NFS-e' : ''} após aprovar.
            </p>
          )}
        </div>
        {onClose ? (
          <Button variant="ghost" onClick={onClose}>
            Fechar
          </Button>
        ) : null}
      </div>

      {!aprovada ? (
        <p className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600 dark:border-slate-700 dark:bg-slate-900/40 dark:text-slate-300">
          Aprove a fatura no passo de conferência acima para liberar o anexo do boleto e da NFS-e.
        </p>
      ) : null}

      {aprovada && !temBoleto ? (
        <p className="rounded-lg border border-slate-200 bg-amber-50/80 px-4 py-3 text-xs leading-relaxed text-slate-700 dark:border-slate-700 dark:bg-amber-950/20 dark:text-slate-200">
          Boleto não anexado: a baixa do título a receber fica bloqueada até anexar o PDF. Use «Gerar boleto» ou
          envie o PDF manualmente. A exceção na baixa existe só para quem tem permissão de aprovação, com motivo na
          auditoria.
        </p>
      ) : null}

      {aprovada ? (
        <div className="space-y-6">
          {titulo?.id && edita ? (
            <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 px-4 py-3 dark:border-slate-700">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-800 dark:text-slate-100">
                  {boletoGerado ? `Boleto ${titulo.boleto_status || 'emitido'}` : 'Gerar boleto'}
                </p>
                <p className="mt-0.5 text-xs text-slate-500">
                  {boletoGerado
                    ? 'Linha digitável e PDF ficam gravados no título e na fatura.'
                    : 'Gera o boleto, grava a linha digitável e anexa o PDF.'}
                </p>
                {titulo.boleto_status === 'erro' && titulo.boleto_ultimo_erro ? (
                  <p className="mt-1 text-xs text-red-600 dark:text-red-400">{titulo.boleto_ultimo_erro}</p>
                ) : null}
              </div>
              {!boletoGerado ? (
                <Button onClick={() => void gerarBoleto()} disabled={gerando} loading={gerando}>
                  {titulo.boleto_status === 'erro' ? 'Tentar de novo' : 'Gerar boleto'}
                </Button>
              ) : null}
              {linhaTitulo ? (
                <Button
                  variant="secondary"
                  onClick={() => {
                    void copiarTexto(linhaTitulo).then((ok) => {
                      toast.showSuccess(ok ? 'Linha digitável copiada.' : 'Não foi possível copiar.')
                    })
                  }}
                >
                  Copiar linha
                </Button>
              ) : null}
              {pixTitulo ? (
                <Button
                  variant="secondary"
                  onClick={() => {
                    void copiarTexto(pixTitulo).then((ok) => {
                      toast.showSuccess(ok ? 'Pix copia e cola copiado.' : 'Não foi possível copiar.')
                    })
                  }}
                >
                  Copiar Pix
                </Button>
              ) : null}
            </div>
          ) : null}

          <div className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Input
                label="Linha digitável"
                value={linha}
                onChange={(e) => setLinha(e.target.value)}
                disabled={!edita}
                hint="Números do boleto (44 a 48 dígitos) — preenchido ao gerar"
              />
              <Input
                label="Nosso número"
                value={nossoNumero}
                onChange={(e) => setNossoNumero(e.target.value)}
                disabled={!edita}
              />
              {fatura.emite_nfse ? (
                <Input
                  label="Número da NFS-e"
                  value={nfseNumero}
                  onChange={(e) => setNfseNumero(e.target.value)}
                  disabled={!edita}
                />
              ) : (
                <p className="self-end text-xs text-slate-500">Esta empresa não emite NFS-e — só o boleto.</p>
              )}
            </div>

            {edita ? (
              <Button onClick={salvarDados} disabled={saving} loading={saving}>
                Salvar dados
              </Button>
            ) : null}
          </div>

          <div className="space-y-3 border-t border-slate-200 pt-6 dark:border-slate-700">
            <p className="text-sm font-medium text-slate-800 dark:text-slate-100">Arquivos</p>
            <ul className="space-y-3">
              {tipos.map((tipo) => {
                const atual = anexoDoTipo(fatura, tipo)
                return (
                  <li
                    key={tipo}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 px-4 py-3 dark:border-slate-700"
                  >
                    <div>
                      <p className="text-sm font-medium text-slate-800 dark:text-slate-100">
                        {TIPO_LABEL[tipo]}
                      </p>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {atual ? atual.nome_original : 'Nenhum arquivo'}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {atual ? (
                        <Button variant="secondary" onClick={() => baixarAnexo(atual)}>
                          Baixar 2ª via
                        </Button>
                      ) : null}
                      {edita ? (
                        <>
                          <input
                            ref={(el) => {
                              inputs.current[tipo] = el
                            }}
                            type="file"
                            className="hidden"
                            accept={
                              tipo === 'nfse_xml'
                                ? '.xml,text/xml,application/xml'
                                : 'application/pdf,.pdf'
                            }
                            onChange={(e) => {
                              const file = e.target.files?.[0]
                              e.target.value = ''
                              if (file) void enviar(tipo, file)
                            }}
                          />
                          <Button
                            variant="secondary"
                            disabled={uploading === tipo}
                            onClick={() => inputs.current[tipo]?.click()}
                          >
                            {atual ? 'Substituir' : 'Enviar'}
                          </Button>
                          {atual ? (
                            <Button
                              variant="ghost"
                              disabled={uploading === tipo}
                              onClick={() => void remover(atual)}
                            >
                              Remover
                            </Button>
                          ) : null}
                        </>
                      ) : null}
                    </div>
                  </li>
                )
              })}
            </ul>
          </div>
        </div>
      ) : null}
    </Card>
  )
}
