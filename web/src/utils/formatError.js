function normalize(text) {
  return String(text || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
}

export function formatUserFriendlyError(rawMessage, knownErrors = {}) {
  const raw = String(rawMessage || '').trim()
  if (!raw) {
    return {
      title: 'Sem erro registrado',
      whatHappened: 'Nenhuma falha detalhada foi informada.',
      howToFix: 'Se o item não concluiu, tente reprocessar apenas este registro.',
      raw: '',
    }
  }

  const norm = normalize(raw)

  for (const [key, entry] of Object.entries(knownErrors || {})) {
    const patterns = entry?.match_any || []
    if (patterns.some((p) => norm.includes(normalize(p)))) {
      return {
        title: key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
        whatHappened:
          entry?.treatment?.description ||
          'O BSoft apresentou uma validação conhecida durante o lançamento.',
        howToFix:
          'O robô tentou a tratativa automática. Confira os dados da nota na planilha e no BSoft antes de tentar novamente.',
        raw,
      }
    }
  }

  if (norm.includes('login') || norm.includes('senha') && norm.includes('invalid') || norm.includes('autentic')) {
    return {
      title: 'Falha de autenticação no BSoft',
      whatHappened: 'O usuário ou a senha do ERP BSoft foram recusados ou a sessão expirou.',
      howToFix: 'Clique em Editar no card Credenciais do ERP, confira seu login/senha e tente novamente.',
      raw,
    }
  }

  if (norm.includes('ravex')) {
    return {
      title: 'Senha Ravex inválida ou ausente',
      whatHappened: 'Não foi possível validar ou informar a senha Ravex exigida para esse lançamento.',
      howToFix: 'Verifique a coluna Senha Ravex na planilha para esta nota fiscal.',
      raw,
    }
  }

  if (norm.includes('nota fiscal ausente') || norm.includes('tipo adc ausente')) {
    return {
      title: 'Dados obrigatórios faltando na planilha',
      whatHappened: 'Esta linha da planilha está sem Nota Fiscal ou Tipo ADC preenchido.',
      howToFix: 'Preencha os campos obrigatórios na planilha Excel e faça o upload novamente.',
      raw,
    }
  }

  if (norm.includes('nao encontrada') || norm.includes('não encontrada') || norm.includes('nenhum registro')) {
    return {
      title: 'Nota Fiscal não localizada no BSoft',
      whatHappened: 'O robô pesquisou a Nota Fiscal no BSoft usando a UF selecionada, mas nenhum registro apareceu.',
      howToFix: 'Confirme se a UF escolhida está correta e se o número da Nota Fiscal existe no BSoft.',
      raw,
    }
  }

  if (norm.includes('timeout') || norm.includes('timed out') || norm.includes('waiting for')) {
    return {
      title: 'Lentidão ou tela não respondeu a tempo',
      whatHappened: 'O sistema BSoft demorou mais que o esperado para carregar uma tela ou botão.',
      howToFix: 'Aguarde alguns instantes e tente reprocessar. Se persistir, peça ao suporte para aumentar o Timeout na aba Admin.',
      raw,
    }
  }

  return {
    title: 'Falha ao processar esta nota',
    whatHappened: 'Ocorreu um impedimento inesperado durante o lançamento no BSoft.',
    howToFix: 'Veja a captura de tela (se disponível) ou abra os Detalhes técnicos abaixo para encaminhar ao suporte.',
    raw,
  }
}
