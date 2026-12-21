import { useRouter } from 'expo-router'
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ActivityIndicator,
  Alert,
  Linking,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  View,
} from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'

import { notificacoes, type NotificacoesPreferencias } from '../../api/client'
import { useAuth } from '../../auth/AuthContext'
import { Avatar } from '../../components/Avatar'
import { Icon } from '../../components/Icon'
import {
  buscarVersaoPublicada,
  haAtualizacao,
  versaoInstalada,
  type VersaoPublicada,
} from '../../lib/atualizacaoApp'
import { radius, type Cores } from '../../lib/brand'
import { useCores, useTema, type PreferenciaTema } from '../../lib/tema'

type StatusAtualizacao =
  | { tipo: 'ocioso' }
  | { tipo: 'verificando' }
  | { tipo: 'atualizado' }
  | { tipo: 'disponivel'; publicada: VersaoPublicada }
  | { tipo: 'erro'; mensagem: string }

const OPCOES_APARENCIA: { id: PreferenciaTema; titulo: string; icone: 'sunny-outline' | 'moon-outline' | 'phone-portrait-outline' }[] = [
  { id: 'light', titulo: 'Claro', icone: 'sunny-outline' },
  { id: 'dark', titulo: 'Escuro', icone: 'moon-outline' },
  { id: 'system', titulo: 'Sistema', icone: 'phone-portrait-outline' },
]

function confirmarSaida(onConfirmar: () => void) {
  const titulo = 'Sair da conta?'
  const mensagem = 'Você vai precisar entrar de novo e escolher a conta da empresa.'
  if (Platform.OS === 'web') {
    if (globalThis.confirm?.(`${titulo}\n\n${mensagem}`)) onConfirmar()
    return
  }
  Alert.alert(titulo, mensagem, [
    { text: 'Cancelar', style: 'cancel' },
    { text: 'Sair', style: 'destructive', onPress: onConfirmar },
  ])
}

export default function PerfilScreen() {
  const styles = usarEstilos()
  const cores = useCores()
  const router = useRouter()
  const { preferencia, definir } = useTema()
  const insets = useSafeAreaInsets()
  const { me, slug, sair } = useAuth()
  const [prefs, setPrefs] = useState<NotificacoesPreferencias | null>(null)
  const [salvando, setSalvando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const [statusAtualizacao, setStatusAtualizacao] = useState<StatusAtualizacao>({ tipo: 'ocioso' })

  const verificarAtualizacao = useCallback(async () => {
    if (Platform.OS !== 'android') {
      setStatusAtualizacao({
        tipo: 'erro',
        mensagem: 'A verificação de atualização está disponível apenas no Android.',
      })
      return
    }
    setStatusAtualizacao({ tipo: 'verificando' })
    const publicada = await buscarVersaoPublicada()
    if (!publicada) {
      setStatusAtualizacao({
        tipo: 'erro',
        mensagem: 'Não foi possível verificar. Confira a conexão e tente de novo.',
      })
      return
    }
    setStatusAtualizacao(haAtualizacao(publicada) ? { tipo: 'disponivel', publicada } : { tipo: 'atualizado' })
  }, [])

  useEffect(() => {
    let vivo = true
    void notificacoes
      .preferencias()
      .then((p) => {
        if (vivo) setPrefs(p)
      })
      .catch(() => {
        if (vivo) setErro('Não foi possível carregar as preferências de notificação.')
      })
    return () => {
      vivo = false
    }
  }, [])

  const salvar = useCallback(
    async (patch: Partial<NotificacoesPreferencias>) => {
      const anterior = prefs
      setSalvando(true)
      setErro(null)
      setPrefs((atual) => ({ ...(atual ?? { push_habilitado: false, push_fila: true }), ...patch }))
      try {
        setPrefs(await notificacoes.atualizar(patch))
      } catch {
        setPrefs(anterior)
        setErro('Não foi possível salvar. Verifique a conexão e tente de novo.')
      } finally {
        setSalvando(false)
      }
    },
    [prefs],
  )

  const papel =
    me?.role === 'admin' ? 'Administrador' : me?.role === 'atendente' ? 'Atendente' : me?.role || '—'
  const pushLigado = prefs?.push_habilitado ?? false
  const filaDesabilitada = !pushLigado || salvando

  const textoStatus = (() => {
    switch (statusAtualizacao.tipo) {
      case 'verificando':
        return { texto: 'Verificando...', estilo: styles.prefAjuda }
      case 'atualizado':
        return { texto: 'Você já está na versão mais recente.', estilo: styles.statusOk }
      case 'disponivel':
        return {
          texto: `Nova versão disponível: ${statusAtualizacao.publicada.version}`,
          estilo: styles.statusDestaque,
        }
      case 'erro':
        return { texto: statusAtualizacao.mensagem, estilo: styles.statusErro }
      default:
        return { texto: 'Veja se há uma versão mais nova do app.', estilo: styles.prefAjuda }
    }
  })()

  return (
    <ScrollView
      style={styles.scroll}
      contentContainerStyle={[styles.box, { paddingTop: Math.max(insets.top, 12) + 8 }]}
    >
      <View style={styles.cabecalho}>
        <Avatar nome={me?.nome || '?'} size={56} />
        <View style={styles.cabecalhoTextos}>
          <Text style={styles.nome} numberOfLines={1}>
            {me?.nome}
          </Text>
          <Text style={styles.email} numberOfLines={1}>
            {me?.email}
          </Text>
          <View style={styles.pills}>
            <View style={styles.pill}>
              <Text style={styles.pillTxt}>{papel}</Text>
            </View>
            <View style={styles.pill} accessibilityLabel={`Conta da empresa: ${slug}`}>
              <Icon name="business-outline" size={13} color={cores.tealDark} />
              <Text style={styles.pillTxt}>{slug}</Text>
            </View>
          </View>
        </View>
      </View>

      <View style={styles.cardSecao}>
        <Text style={styles.secaoTitulo}>Notificações</Text>
        <View style={styles.linha}>
          <View style={styles.textos}>
            <Text style={styles.prefTitulo}>Notificações neste celular</Text>
            <Text style={styles.prefAjuda}>
              Receba avisos de mensagens e de chats aguardando atendimento.
            </Text>
          </View>
          {prefs ? (
            <Switch
              accessibilityLabel="Notificações neste celular"
              value={pushLigado}
              disabled={salvando}
              onValueChange={(valor) => void salvar({ push_habilitado: valor })}
              trackColor={{ true: cores.teal, false: cores.trilhaDesligada }}
              thumbColor={cores.sobre}
            />
          ) : (
            <ActivityIndicator color={cores.teal} />
          )}
        </View>
        <View style={styles.separador} />
        <View style={styles.linha}>
          <View style={styles.textos}>
            <Text style={[styles.prefTitulo, !pushLigado && styles.textoDesabilitado]}>
              Avisar sobre a fila de espera
            </Text>
            <Text style={styles.prefAjuda}>
              {pushLigado
                ? 'Um lembrete a cada poucos minutos enquanto houver fila.'
                : 'Ative as notificações neste celular para usar.'}
            </Text>
          </View>
          <Switch
            accessibilityLabel="Avisar sobre a fila de espera"
            value={prefs?.push_fila ?? true}
            disabled={filaDesabilitada}
            onValueChange={(valor) => void salvar({ push_fila: valor })}
            trackColor={{ true: cores.teal, false: cores.trilhaDesligada }}
            thumbColor={cores.sobre}
            style={filaDesabilitada ? styles.switchDesabilitado : undefined}
          />
        </View>
        {erro ? <Text style={styles.erro}>{erro}</Text> : null}
      </View>

      <View style={styles.cardSecao}>
        <Text style={styles.secaoTitulo}>Aparência</Text>
        <Text style={styles.prefAjuda}>
          Claro, escuro ou igual ao sistema — mesmas cores do painel web.
        </Text>
        <View style={styles.aparenciaOpcoes}>
          {OPCOES_APARENCIA.map((opcao) => {
            const ativo = preferencia === opcao.id
            return (
              <Pressable
                key={opcao.id}
                accessibilityRole="button"
                accessibilityLabel={`Tema ${opcao.titulo}`}
                accessibilityState={{ selected: ativo }}
                style={[styles.aparenciaOpcao, ativo && styles.aparenciaOpcaoAtiva]}
                onPress={() => definir(opcao.id)}
              >
                <Icon name={opcao.icone} size={18} color={ativo ? cores.sobre : cores.muted} />
                <Text style={[styles.aparenciaTxt, ativo && styles.aparenciaTxtAtiva]}>{opcao.titulo}</Text>
              </Pressable>
            )
          })}
        </View>
      </View>

      <View style={styles.cardSecao}>
        <Text style={styles.secaoTitulo}>Conta</Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Alterar senha"
          style={({ pressed }) => [styles.linha, pressed && styles.linhaPressionada]}
          onPress={() => router.push('/trocar-senha?origem=perfil')}
        >
          <Icon name="key-outline" size={20} color={cores.muted} />
          <Text style={[styles.prefTitulo, styles.textos]}>Alterar senha</Text>
          <Icon name="chevron-forward" size={18} color={cores.muted} />
        </Pressable>
      </View>

      <View style={styles.cardSecao}>
        <Text style={styles.secaoTitulo}>Atualizações</Text>
        <View style={styles.linha}>
          <View style={styles.textos}>
            <Text style={styles.prefTitulo}>Versão {versaoInstalada()}</Text>
            <Text style={textoStatus.estilo}>{textoStatus.texto}</Text>
          </View>
          {statusAtualizacao.tipo === 'disponivel' ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Baixar a versão ${statusAtualizacao.publicada.version}`}
              style={styles.botaoPrimario}
              onPress={() => void Linking.openURL(statusAtualizacao.publicada.download_url)}
            >
              <Icon name="cloud-download-outline" size={16} color={cores.sobre} />
              <Text style={styles.botaoPrimarioTxt}>Baixar</Text>
            </Pressable>
          ) : (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Verificar atualizações"
              disabled={statusAtualizacao.tipo === 'verificando'}
              style={styles.botaoSecundario}
              onPress={() => void verificarAtualizacao()}
            >
              {statusAtualizacao.tipo === 'verificando' ? (
                <ActivityIndicator size="small" color={cores.teal} />
              ) : (
                <Text style={styles.botaoSecundarioTxt}>Verificar</Text>
              )}
            </Pressable>
          )}
        </View>
      </View>

      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Sair e trocar instância"
        style={styles.botaoSair}
        onPress={() => confirmarSaida(() => void sair())}
      >
        <Icon name="log-out-outline" size={20} color={cores.danger} />
        <Text style={styles.botaoSairTxt}>Sair e trocar instância</Text>
      </Pressable>
    </ScrollView>
  )
}


function usarEstilos() {
  const cores = useCores()
  return useMemo(() => criarEstilos(cores), [cores])
}

function criarEstilos(cores: Cores) {
  return StyleSheet.create({
    scroll: { flex: 1, backgroundColor: cores.deck },
    box: { flexGrow: 1, paddingHorizontal: 20, paddingBottom: 24, gap: 14 },
    cabecalho: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 14,
      backgroundColor: cores.white,
      borderRadius: radius.lg,
      padding: 16,
    },
    cabecalhoTextos: { flex: 1, gap: 2 },
    nome: { fontSize: 18, fontWeight: '700', color: cores.navy },
    email: { fontSize: 14, color: cores.muted },
    pills: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 6 },
    pill: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 4,
      backgroundColor: cores.tealSoft,
      paddingHorizontal: 10,
      paddingVertical: 4,
      borderRadius: radius.full,
    },
    pillTxt: { fontSize: 12, fontWeight: '600', color: cores.tealDark },
    cardSecao: {
      backgroundColor: cores.white,
      borderRadius: radius.lg,
      paddingHorizontal: 16,
      paddingTop: 14,
      paddingBottom: 6,
    },
    secaoTitulo: {
      fontSize: 12,
      fontWeight: '700',
      color: cores.muted,
      textTransform: 'uppercase',
      letterSpacing: 0.6,
      marginBottom: 2,
    },
    linha: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 12,
      paddingVertical: 12,
      minHeight: 48,
    },
    linhaPressionada: { opacity: 0.6 },
    textos: { flex: 1, gap: 2 },
    prefTitulo: { fontSize: 15, fontWeight: '600', color: cores.navy },
    prefAjuda: { fontSize: 13, color: cores.muted },
    textoDesabilitado: { color: cores.muted },
    switchDesabilitado: { opacity: 0.5 },
    separador: { height: 1, backgroundColor: cores.border },
    erro: { color: cores.danger, fontSize: 13, paddingBottom: 10 },
    statusOk: { fontSize: 13, color: cores.tealDark },
    statusDestaque: { fontSize: 13, fontWeight: '700', color: cores.tealDark },
    statusErro: { fontSize: 13, color: cores.danger },
    botaoPrimario: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 6,
      minHeight: 40,
      paddingHorizontal: 14,
      borderRadius: radius.md,
      backgroundColor: cores.teal,
    },
    botaoPrimarioTxt: { fontSize: 14, fontWeight: '700', color: cores.sobre },
    botaoSecundario: {
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: 40,
      minWidth: 92,
      paddingHorizontal: 14,
      borderRadius: radius.md,
      borderWidth: 1,
      borderColor: cores.border,
      backgroundColor: cores.deck,
    },
    botaoSecundarioTxt: { fontSize: 14, fontWeight: '600', color: cores.navy },
    aparenciaOpcoes: { flexDirection: 'row', gap: 8, marginTop: 10, marginBottom: 10 },
    aparenciaOpcao: {
      flex: 1,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 6,
      paddingVertical: 10,
      borderRadius: radius.md,
      borderWidth: 1,
      borderColor: cores.border,
      backgroundColor: cores.deck,
    },
    aparenciaOpcaoAtiva: { backgroundColor: cores.teal, borderColor: cores.teal },
    aparenciaTxt: { fontSize: 13, fontWeight: '600', color: cores.muted },
    aparenciaTxtAtiva: { color: cores.sobre },
    botaoSair: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      gap: 8,
      backgroundColor: cores.white,
      borderRadius: radius.md,
      paddingVertical: 14,
      borderWidth: 1,
      borderColor: cores.dangerBg,
    },
    botaoSairTxt: { color: cores.danger, fontWeight: '700', fontSize: 15 },
  })
}
