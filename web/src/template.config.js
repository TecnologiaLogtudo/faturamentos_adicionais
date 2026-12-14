export const templateConfig = {
  brand: {
    name: 'LogTudo',
    highlight: 'Faturamento',
    subtitle: 'AUTOMAÇÃO v2.0',
    logoPath: '/brand/logos/logo_logtudo.png',
  },
  navItems: [
    { id: 'faturamento', label: 'Faturamento' },
    { id: 'historico', label: 'Histórico' },
    { id: 'admin', label: 'Admin' },
  ],
  phases: [
    { id: 'F1', title: 'Leitura', subtitle: 'Validação Planilha' },
    { id: 'F2', title: 'Login', subtitle: 'Sessão BSoft' },
    { id: 'F3', title: 'Busca', subtitle: 'Localizar NF' },
    { id: 'F4', title: 'Lançamento', subtitle: 'Adicional & Frete' },
    { id: 'F5', title: 'Envio', subtitle: 'CT-e & Planilha' },
  ],
  requiredColumns: [
    { key: 'nota_fiscal', label: 'Nota Fiscal', hint: 'Número da NF de origem' },
    { key: 'tipo_adc', label: 'Tipo ADC', hint: 'Descarga, Pedágio, Pernoite, Reentrega...' },
    { key: 'valor_cte', label: 'Valor CT-e', hint: 'Valor do adicional a faturar' },
    { key: 'senha_ravex', label: 'Senha Ravex', hint: 'Senha de autorização Ravex' },
    { key: 'transporte', label: 'Transporte', hint: 'Nº Transporte / Origem' },
    { key: 'cte_output', label: 'Saída CT-e', hint: 'Coluna onde o CT-e gerado será gravado' },
  ],
  ufs: ['Bahia', 'Ceará', 'Pernambuco'],
  acceptedExtensions: '.xlsx,.xls,.csv',
}
