import { useMemo } from 'react'
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native'

import { Icon } from './Icon'
import { radius, type Cores } from '../lib/brand'
import { useCores } from '../lib/tema'

/** Faixa discreta no topo: nova versão do APK disponível para baixar e instalar por cima. */
export function AvisoAtualizacao({
  versao,
  urlDownload,
  onFechar,
}: {
  versao: string
  urlDownload: string
  onFechar: () => void
}) {
  const cores = useCores()
  const estilos = useMemo(() => criarEstilos(cores), [cores])

  return (
    <View style={estilos.faixa} accessibilityRole="alert">
      <Icon name="cloud-download-outline" size={22} color={cores.tealDark} />
      <View style={estilos.textos}>
        <Text style={estilos.titulo}>Nova versão disponível ({versao})</Text>
        <Text style={estilos.ajuda}>Baixe e instale o APK para usar a versão mais recente.</Text>
      </View>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`Atualizar para a versão ${versao}`}
        style={estilos.botao}
        onPress={() => void Linking.openURL(urlDownload)}
      >
        <Text style={estilos.botaoTxt}>Atualizar</Text>
      </Pressable>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Fechar aviso de atualização"
        hitSlop={8}
        onPress={onFechar}
      >
        <Icon name="close" size={20} color={cores.muted} />
      </Pressable>
    </View>
  )
}

function criarEstilos(cores: Cores) {
  return StyleSheet.create({
    faixa: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 10,
      backgroundColor: cores.tealSoft,
      borderBottomWidth: 1,
      borderBottomColor: cores.border,
      paddingHorizontal: 14,
      paddingVertical: 10,
    },
    textos: { flex: 1, gap: 2 },
    titulo: { fontSize: 14, fontWeight: '700', color: cores.navy },
    ajuda: { fontSize: 12, color: cores.muted },
    botao: {
      backgroundColor: cores.teal,
      borderRadius: radius.md,
      paddingHorizontal: 12,
      paddingVertical: 8,
    },
    botaoTxt: { color: cores.sobre, fontWeight: '700', fontSize: 13 },
  })
}
