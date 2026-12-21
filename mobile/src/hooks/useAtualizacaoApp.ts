import { useCallback, useEffect, useRef, useState } from 'react'
import { AppState } from 'react-native'

import {
  buscarVersaoPublicada,
  haAtualizacao,
  type VersaoPublicada,
} from '../lib/atualizacaoApp'

/** Intervalo mínimo entre checagens ao voltar para o app (evita requisições a cada troca de tela). */
const INTERVALO_MINIMO_MS = 60 * 60 * 1000

/**
 * Verifica se há APK mais novo publicado. Checa ao abrir o app e ao voltar do segundo plano.
 * `fechar()` esconde o aviso só nesta sessão — ao reabrir o app, ele volta se ainda houver versão nova.
 */
export function useAtualizacaoApp() {
  const [publicada, setPublicada] = useState<VersaoPublicada | null>(null)
  const [fechadaPara, setFechadaPara] = useState<string | null>(null)
  const ultimaChecagem = useRef(0)

  const verificar = useCallback(async (forcar: boolean) => {
    const agora = Date.now()
    if (!forcar && agora - ultimaChecagem.current < INTERVALO_MINIMO_MS) return
    ultimaChecagem.current = agora
    const versao = await buscarVersaoPublicada()
    if (versao) setPublicada(versao)
  }, [])

  useEffect(() => {
    void verificar(true)
    const assinatura = AppState.addEventListener('change', (estado) => {
      if (estado === 'active') void verificar(false)
    })
    return () => assinatura.remove()
  }, [verificar])

  const disponivel = haAtualizacao(publicada) && publicada.version !== fechadaPara ? publicada : null

  return {
    disponivel,
    fechar: () => setFechadaPara(publicada?.version ?? null),
  }
}
