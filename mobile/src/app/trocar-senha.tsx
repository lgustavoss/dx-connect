import { Stack, useLocalSearchParams } from 'expo-router'

import { useAuth } from '../auth/AuthContext'
import { headerTema } from '../lib/brand'
import { useCores } from '../lib/tema'
import { TrocarSenhaScreen } from '../screens/TrocarSenha'

export default function TrocarSenhaPage() {
  const cores = useCores()
  const { me } = useAuth()
  const { origem } = useLocalSearchParams<{ origem?: string }>()
  // Troca obrigatória nunca vira voluntária, mesmo com o parâmetro na URL.
  const voluntaria = origem === 'perfil' && !me?.must_change_password
  return (
    <>
      <Stack.Screen
        options={{
          headerShown: true,
          title: voluntaria ? 'Alterar senha' : 'Trocar senha',
          headerBackVisible: voluntaria,
          gestureEnabled: voluntaria,
          ...headerTema(cores),
        }}
      />
      <TrocarSenhaScreen voluntaria={voluntaria} />
    </>
  )
}
