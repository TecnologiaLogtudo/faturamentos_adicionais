import pandas as pd
import warnings
import os
import re
from core.utils.logger import Logger

# Ignorar avisos do openpyxl sobre estilos padrão do Excel
warnings.filterwarnings('ignore', category=UserWarning, module='openpyxl')

# Instancia o logger no padrão do projeto
logger = Logger()

def limpar_texto(texto):
    """Limpa o texto para facilitar a comparação (minúsculas, sem espaços extras)."""
    if pd.isna(texto):
        return ""
    return str(texto).strip().lower()

def limpar_chave(valor):
    """Garante que números de transporte como 12345.0 virem '12345' para não errar o cruzamento."""
    if pd.isna(valor):
        return ""
    txt = str(valor).strip()
    if txt.endswith('.0'):
        txt = txt[:-2]
    return txt

def _localizar_cabecalho(df, mapa_colunas):
    """Retorna a linha do cabeçalho e os índices reconhecidos nas 10 primeiras linhas."""
    for i in range(min(10, len(df))):
        indices = {chave: -1 for chave in mapa_colunas}
        matches = 0
        for col_idx, valor_celula in enumerate(df.iloc[i].tolist()):
            valor_limpo = limpar_texto(valor_celula)
            for chave_padrao, variacoes in mapa_colunas.items():
                if valor_limpo in variacoes:
                    indices[chave_padrao] = col_idx
                    matches += 1
                    break
        if matches >= 2:
            return i, indices
    return -1, {chave: -1 for chave in mapa_colunas}

def processar_planilha_logtudo_agrupada(caminho_arquivo_entrada, caminho_arquivo_saida=None, uf=None):
    if not caminho_arquivo_entrada:
        logger.error("Nenhum arquivo de entrada fornecido. Processo cancelado.")
        return None
        
    logger.info(f"Iniciando o processamento e agrupamento do arquivo: {caminho_arquivo_entrada}")
    
    if not caminho_arquivo_saida:
        diretorio = os.path.dirname(caminho_arquivo_entrada)
        nome_arquivo = os.path.basename(caminho_arquivo_entrada)
        caminho_arquivo_saida = os.path.join(diretorio, f"Processado_Agrupado_{nome_arquivo}")

    mapa_colunas = {
        'ID': ['id', 'senha', 'senha ravex', 'id ravex'],
        'Tipo de custo': ['tipo de custo', 'tipo adc', 'tipo do custo'],
        'Nota fiscal': ['nota fiscal', 'nf'],
        'Transporte': ['transporte', 'transporte adc', 'transporte adc criado', 'transporte criado'],
        'Valor aprovado': ['valor aprovado']
    }

    try:
        todas_as_abas = pd.read_excel(caminho_arquivo_entrada, sheet_name=None, header=None)
        
        # 1. Identificar a aba alvo ("Logtudo" ou "Base")
        nome_aba_base = None
        nome_aba_zle = None
        
        for nome_aba in todas_as_abas.keys():
            nome_limpo = str(nome_aba).lower()
            if 'logtudo' in nome_limpo or 'base' in nome_limpo:
                nome_aba_base = nome_aba
            elif 'zle' in nome_limpo:
                nome_aba_zle = nome_aba

        # Alguns relatórios legados chegam com nomes genéricos, como
        # "relatorio (58)". Nesse caso, identifica a base pelos cabeçalhos.
        if not nome_aba_base:
            for nome_aba, df_aba in todas_as_abas.items():
                indice, _ = _localizar_cabecalho(df_aba, mapa_colunas)
                if indice != -1:
                    nome_aba_base = nome_aba
                    logger.info(
                        f"Aba Base identificada pelos cabeçalhos: '{nome_aba_base}' "
                        f"(linha {indice + 1})."
                    )
                    break

        if not nome_aba_base:
            abas = ", ".join(str(nome) for nome in todas_as_abas.keys()) or "nenhuma"
            raise ValueError(
                "Não foi possível identificar a aba base por nome ou cabeçalhos. "
                f"Abas encontradas: {abas}"
            )

        logger.success(f"Aba Base identificada: '{nome_aba_base}'")
        df_bruto = todas_as_abas[nome_aba_base]

        # 2. Localizar cabeçalho da Base
        indice_cabecalho, mapeamento_indices = _localizar_cabecalho(df_bruto, mapa_colunas)
        if indice_cabecalho != -1:
            logger.success(f"Cabeçalho encontrado na linha {indice_cabecalho + 1} do Excel.")
                
        if indice_cabecalho == -1:
            raise ValueError(f"Não foi possível identificar o cabeçalho na aba '{nome_aba_base}'.")

        # 3. Extrair os dados da Base
        logger.info("Extraindo dados da Base...")
        df_dados = pd.read_excel(caminho_arquivo_entrada, sheet_name=nome_aba_base, header=indice_cabecalho)
        
        colunas_para_extrair = {df_dados.columns[idx]: chave for chave, idx in mapeamento_indices.items() if idx != -1}
        df_extraido = df_dados[list(colunas_para_extrair.keys())].copy()
        df_extraido.rename(columns=colunas_para_extrair, inplace=True)
        df_extraido.dropna(how='all', inplace=True)
        
        # 4. BUSCAR VALORES DA ABA ZLE
        if nome_aba_zle and 'Transporte' in df_extraido.columns:
            logger.info(f"Cruzando dados com a aba '{nome_aba_zle}'...")
            df_zle = pd.read_excel(caminho_arquivo_entrada, sheet_name=nome_aba_zle, header=0)
            
            col_transp_zle = next((c for c in df_zle.columns if re.search(r'nº transporte', str(c), re.IGNORECASE)), None)
            col_frete = next((c for c in df_zle.columns if str(c).strip().lower() == 'val frete - zf02'), None)
            col_centro = next((c for c in df_zle.columns if str(c).lower().strip() == 'centro'), None)
            col_codigo_imposto = next((c for c in df_zle.columns if re.search(r'código.*imposto', str(c), re.IGNORECASE)), None)
            
            if col_transp_zle and col_centro:
                df_extraido['Chave_Temp'] = df_extraido['Transporte'].apply(limpar_chave)
                df_zle['Chave_Temp'] = df_zle[col_transp_zle].apply(limpar_chave)
                
                colunas_para_merge = ['Chave_Temp', col_centro]
                if col_frete:
                    colunas_para_merge.append(col_frete)
                if col_codigo_imposto:
                    colunas_para_merge.append(col_codigo_imposto)
                
                df_zle_subset = df_zle[colunas_para_merge].drop_duplicates(subset=['Chave_Temp'])
                
                df_extraido = pd.merge(df_extraido, df_zle_subset, on='Chave_Temp', how='left')
                
                renames = {col_centro: 'Centro'}
                if col_frete:
                    renames[col_frete] = 'Valor Frete'
                if col_codigo_imposto:
                    renames[col_codigo_imposto] = 'Código de imposto'
                
                df_extraido.rename(columns=renames, inplace=True)
                df_extraido.drop('Chave_Temp', axis=1, inplace=True)
                
                colunas_adicionadas = ['Centro']
                if col_frete:
                    colunas_adicionadas.append('Valor Frete')
                if col_codigo_imposto:
                    colunas_adicionadas.append('Código de imposto')
                logger.success(f"Colunas {', '.join(colunas_adicionadas)} adicionadas com sucesso.")
            else:
                logger.warning("Colunas necessárias (Transporte ou Centro) não encontradas na ZLE.")
        
        # Fallback para "Valor Frete" caso não tenha vindo da ZLE
        if 'Valor Frete' not in df_extraido.columns:
            if 'Valor aprovado' in df_extraido.columns:
                df_extraido['Valor Frete'] = df_extraido['Valor aprovado']
                logger.info("Usando coluna 'Valor aprovado' da aba Base como Valor Frete.")
            else:
                df_extraido['Valor Frete'] = 0
                logger.warning("Nenhuma coluna de valor de frete encontrada (nem ZLE nem Base).")
        else:
            # Caso a ZLE não tenha preenchido tudo, usamos o Valor aprovado nas linhas vazias
            if 'Valor aprovado' in df_extraido.columns:
                df_extraido['Valor Frete'] = df_extraido['Valor Frete'].fillna(df_extraido['Valor aprovado'])

        # Garantir que as outras colunas existam mesmo se a ZLE falhou
        if 'Centro' not in df_extraido.columns: df_extraido['Centro'] = 'Sem Centro'
        if 'Código de imposto' not in df_extraido.columns: df_extraido['Código de imposto'] = ''

        # ---------------------------------------------------------
        # 5. NOVA FUNCIONALIDADE: TRATAMENTO E AGRUPAMENTO
        # ---------------------------------------------------------
        logger.info("Tratando nomes das colunas e agrupando tabelas...")
        
        # Renomear colunas
        df_extraido.rename(columns={
            'ID': 'Senha Ravex',
            'Transporte': 'Nº Transporte',
            'Centro': 'Tipo Cte'
        }, inplace=True)
        
        # Criar a nova coluna CTe gerado vazia
        df_extraido['CTe gerado'] = ""
        
        # Garantir que Valor Frete é numérico para conseguir somar depois
        def _limpar_valor_frete(val):
            if pd.isna(val) or str(val).strip() == "":
                return 0.0
            if isinstance(val, (int, float)):
                return float(val)
            s = str(val).strip()
            if ',' in s and '.' in s:
                s = s.replace('.', '').replace(',', '.')
            elif ',' in s:
                s = s.replace(',', '.')
            try:
                return float(s)
            except ValueError:
                return 0.0

        df_extraido['Valor Frete'] = df_extraido['Valor Frete'].apply(_limpar_valor_frete)
        
        # Reordenar colunas para ficar visualmente bonito
        ordem_colunas = ['Senha Ravex', 'Tipo de custo', 'Nota fiscal', 'Nº Transporte', 'Valor Frete', 'Tipo Cte', 'Código de imposto', 'CTe gerado']
        df_extraido = df_extraido[[c for c in ordem_colunas if c in df_extraido.columns]]

        lista_relatorio = []
        
        # Lista para armazenar os dados de cada tabela (para uso futuro)
        tabelas_data = []
        
        # Pega todos os tipos de Cte únicos (removendo vazios e normalizando)
        df_extraido['Tipo Cte'] = df_extraido['Tipo Cte'].fillna('NÃO IDENTIFICADO')
        tipos_unicos = df_extraido['Tipo Cte'].unique()

        for tipo in tipos_unicos:
            # Filtra os dados deste "Tipo Cte" específico
            df_tipo = df_extraido[df_extraido['Tipo Cte'] == tipo].copy()
            
            if df_tipo.empty:
                continue
                
            # Coletar todos os valores únicos válidos separados por vírgula para a linha de Resumo
            todas_senhas = ', '.join([str(x).strip() for x in df_tipo['Senha Ravex'].unique() if pd.notna(x) and str(x).strip()])
            todas_nfs = ', '.join([str(x).strip() for x in df_tipo['Nota fiscal'].unique() if pd.notna(x) and str(x).strip()])
            todos_transportes = ', '.join([str(x).strip() for x in df_tipo['Nº Transporte'].unique() if pd.notna(x) and str(x).strip()])
            
            # Obter o último tipo de custo e a soma solicitados
            ultimo_tipo_custo = df_tipo['Tipo de custo'].iloc[-1]  # Último tipo de custo
            soma_frete = df_tipo['Valor Frete'].sum()
                
            # Coletar os arrays de dados para cada tabela
            tabelas_data.append({
                'tipo_custo': ultimo_tipo_custo,  # Último tipo de custo
                'senha_ravex': df_tipo['Senha Ravex'].tolist(),
                'nota_fiscal': df_tipo['Nota fiscal'].tolist(),
                'transporte': df_tipo['Nº Transporte'].tolist(),
                'valor_cte': soma_frete  # Adicionar valor total
            })
            
            # Montar a linha de resumo (Dicionário com as colunas)
            codigo_imposto_resumo = df_tipo['Código de imposto'].iloc[-1] if 'Código de imposto' in df_tipo.columns else ''
            linha_resumo = pd.DataFrame([{
                'Senha Ravex': todas_senhas,
                'Tipo de custo': 'RESUMO ->', 
                'Nota fiscal': todas_nfs,
                'Nº Transporte': todos_transportes,
                'Valor Frete': soma_frete,
                'Tipo Cte': tipo,
                'Código de imposto': codigo_imposto_resumo,
                'CTe gerado': ''
            }])
            
            # Linha em branco para separar as tabelas
            linha_branca = pd.DataFrame([{col: '' for col in df_extraido.columns}])
            
            # Empilhar: Tabela do tipo -> Resumo -> Linha Branca
            lista_relatorio.append(df_tipo)
            lista_relatorio.append(linha_resumo)
            lista_relatorio.append(linha_branca)

        # Junta tudo de volta em um único DataFrame formatado
        if lista_relatorio:
            df_final = pd.concat(lista_relatorio, ignore_index=True)
            logger.success("Tratamento e agrupamento concluídos.")
        else:
            logger.warning("Nenhum dado válido para agrupar.")
            df_final = df_extraido

        # ---------------------------------------------------------

        # 6. Criar DataFrame de preview (apenas resumos de cada bloco)
        df_preview = df_final[df_final['Tipo de custo'] == 'RESUMO ->'].copy() if 'Tipo de custo' in df_final.columns else pd.DataFrame()
        
        # 7. Salvar o novo arquivo Excel
        logger.info(f"Gerando arquivo final: {caminho_arquivo_saida}")
        with pd.ExcelWriter(caminho_arquivo_saida, engine='openpyxl') as writer:
            # Salva aba base cortando nome se muito grande pro Excel (máx 31 chars)
            nome_base_sheet = f"Base ({str(nome_aba_base)[:20]})"
            todas_as_abas[nome_aba_base].to_excel(writer, sheet_name=nome_base_sheet, index=False, header=False)
            
            # Salvar a aba Preview com apenas os resumos (para pré-visualização)
            if not df_preview.empty:
                df_preview.to_excel(writer, sheet_name='Preview', index=False)
                logger.success(f"Aba 'Preview' gerada com {len(df_preview)} resumos.")
            
            # Salvar a nova aba tratada e agrupada (com todos os dados)
            df_final.to_excel(writer, sheet_name='Dados Extraídos', index=False)
            
            for nome_aba, df_aba in todas_as_abas.items():
                if nome_aba == nome_aba_base:
                    continue
                nome_limpo = str(nome_aba).lower()
                if 'zle' in nome_limpo or 'valores' in nome_limpo:
                    df_aba.to_excel(writer, sheet_name=str(nome_aba)[:31], index=False, header=False)

        logger.success("Processo concluído com sucesso!")
        return caminho_arquivo_saida, tabelas_data

    except Exception as e:
        logger.error(f"Ocorreu um erro durante a execução: {e}")
        raise RuntimeError(f"Falha ao agrupar a planilha: {e}") from e
