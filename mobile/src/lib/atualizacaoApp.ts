import Constants from 'expo-constants'
import { Platform } from 'react-native'

/**
 * Manifesto publicado pelo workflow «DeskRudder Mobile Android» junto com o APK
 * (Release `mobile-android`). Atualizado a cada build de release.
 */
export const URL_VERSAO_PUBLICADA =
  'https://github.com/lgustavoss/dx-connect/releases/download/mobile-android/version.json'

export type VersaoPublicada = {
  version: string
  download_url: string
}

/** Versão do app instalado (`expo.version` em app.json, embutida no build). */
export function versaoInstalada(): string {
  return Constants.expoConfig?.version ?? '0.0.0'
}

/** Compara versões tipo "1.10.0" > "1.9.2". Retorna > 0 se `a` é mais nova que `b`. */
export function compararVersoes(a: string, b: string): number {
  const partesA = a.split('.').map((parte) => parseInt(parte, 10) || 0)
  const partesB = b.split('.').map((parte) => parseInt(parte, 10) || 0)
  const tamanho = Math.max(partesA.length, partesB.length)
  for (let i = 0; i < tamanho; i++) {
    const diferenca = (partesA[i] ?? 0) - (partesB[i] ?? 0)
    if (diferenca !== 0) return diferenca
  }
  return 0
}

function linkDeDownloadValido(url: string): boolean {
  try {
    const { protocol, hostname } = new URL(url)
    return protocol === 'https:' && hostname === 'github.com'
  } catch {
    return false
  }
}

/**
 * Busca o manifesto publicado. Só Android (é o único canal de APK).
 * Falhas (offline, timeout, JSON inválido) devolvem `null` em silêncio — nunca travam o app.
 */
export async function buscarVersaoPublicada(timeoutMs = 8000): Promise<VersaoPublicada | null> {
  if (Platform.OS !== 'android') return null
  const controlador = new AbortController()
  const timer = setTimeout(() => controlador.abort(), timeoutMs)
  try {
    const res = await fetch(URL_VERSAO_PUBLICADA, {
      headers: { Accept: 'application/json' },
      signal: controlador.signal,
    })
    if (!res.ok) return null
    const json: unknown = await res.json()
    if (!json || typeof json !== 'object') return null
    const { version, download_url } = json as Record<string, unknown>
    if (typeof version !== 'string' || typeof download_url !== 'string') return null
    if (!linkDeDownloadValido(download_url)) return null
    return { version, download_url }
  } catch {
    return null
  } finally {
    clearTimeout(timer)
  }
}

/** Só considera atualização quando a versão publicada é estritamente mais nova que a instalada. */
export function haAtualizacao(publicada: VersaoPublicada | null): publicada is VersaoPublicada {
  return publicada !== null && compararVersoes(publicada.version, versaoInstalada()) > 0
}
