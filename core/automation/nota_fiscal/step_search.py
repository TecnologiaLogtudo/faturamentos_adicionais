# -*- coding: utf-8 -*-
"""
Etapa de busca da nota fiscal e extração inicial do CT-e.
"""

class NotaFiscalStepSearchMixin:
    """Métodos do workflow para NotaFiscalStepSearchMixin."""

    _NF_INPUT_SELECTOR = 'input[name="busca_nDoc"]'

    def _search_page_state(self, page):
        """Coleta contexto seguro para diagnosticar falhas de renderização."""
        try:
            state = page.evaluate('''() => {
                const filter = document.querySelector('div.rg-busca-rapida');
                const input = document.querySelector('input[name="busca_nDoc"]');
                const login = document.querySelector('input[name="usuario"]');
                const visible = (element) => !!element && !!(
                    element.offsetWidth || element.offsetHeight || element.getClientRects().length
                );
                return {
                    filterPresent: !!filter,
                    filterClosed: !!(filter && filter.classList.contains('rg-busca-rapida-close')),
                    filterClass: filter ? filter.className : null,
                    inputPresent: !!input,
                    inputVisible: visible(input),
                    loginVisible: visible(login),
                };
            }''')
        except Exception as error:
            state = {"diagnosticError": str(error)}
        state["url"] = getattr(page, "url", "desconhecida")
        return state

    def _expand_search_filter(self, page):
        """Tenta abrir o filtro sem clicar em ícones fora da área de busca."""
        expand_selectors = [
            'div.rg-busca-rapida i.fa-chevron-up',
            'div.rg-busca-rapida i[class*="chevron"]',
            'div.rg-busca-rapida .expand-btn',
            'div.rg-busca-rapida [class*="expand"]',
            'div.rg-busca-rapida',
        ]

        for selector in expand_selectors:
            try:
                if not page.is_visible(selector):
                    continue
                if not self._set_tag(f"expand_filter.open:{selector}"):
                    return False
                page.click(selector, force=True)
                self.gui.log(f"Clicou para expandir usando: {selector}")
                self.delay.custom(500)
                return True
            except Exception as error:
                self.gui.log(
                    f"Não foi possível expandir usando '{selector}': {error}",
                    level="debug",
                )
        return False

    def _wait_for_nf_input(self, page):
        """Aguarda o campo e abre o filtro quando ele está recolhido ou oculto."""
        state = self._search_page_state(page)
        if state.get("loginVisible"):
            raise Exception(
                "Sessão expirada ou redirecionada para login antes da busca; "
                f"estado={state}"
            )

        if state.get("filterClosed"):
            self.gui.log("Filtro detectado como recolhido (.rg-busca-rapida-close). Expandindo...")
            self._expand_search_filter(page)

        try:
            page.wait_for_selector(
                self._NF_INPUT_SELECTOR,
                state='visible',
                timeout=2000,
            )
            return page.locator(self._NF_INPUT_SELECTOR)
        except Exception:
            state = self._search_page_state(page)

        if state.get("loginVisible"):
            raise Exception(
                "Sessão expirada ou redirecionada para login antes da busca; "
                f"estado={state}"
            )

        # A visibilidade do campo é a fonte de verdade. A classe *-close varia
        # entre versões do portal e não pode ser a única condição de expansão.
        self.gui.log(
            "Campo de Nota Fiscal ainda não está visível. Tentando abrir o filtro...",
            level="warning",
        )
        self._expand_search_filter(page)

        try:
            page.wait_for_selector(
                self._NF_INPUT_SELECTOR,
                state='visible',
                timeout=15000,
            )
            return page.locator(self._NF_INPUT_SELECTOR)
        except Exception as error:
            state = self._search_page_state(page)
            raise Exception(
                "Campo de busca da Nota Fiscal não ficou visível após aguardar e "
                f"tentar expandir o filtro: url={state.get('url')}; "
                f"filterPresent={state.get('filterPresent')}; "
                f"filterClass={state.get('filterClass')!r}; "
                f"inputPresent={state.get('inputPresent')}; "
                f"inputVisible={state.get('inputVisible')}; "
                f"loginVisible={state.get('loginVisible')}; erro={error}"
            ) from error

    def expand_filter_and_search(self, page, nota_fiscal, should_expand=True):
        """Expande filtro e pesquisa nota fiscal"""

        # Aguardar página carregar completamente
        try:
            if not self._set_tag("expand_filter.wait_load"):
                return
            page.wait_for_load_state('load', timeout=5000)
        except:
            self.gui.log("Continuando sem networkidle", level="warning")

        if not self._set_tag("expand_filter.delay_before_check"):
            return
        self.delay.custom(self.interaction_delay)

        # A classe ajuda no diagnóstico, mas a visibilidade do campo é a fonte
        # de verdade, pois o portal já apresentou o filtro fechado sem a classe.
        if not self._set_tag("expand_filter.check_state"):
            return
        initial_state = self._search_page_state(page)
        self.gui.log(f"Estado inicial do filtro de busca: {initial_state}", level="debug")

        if not self._set_tag("expand_filter.delay_before_fill"):
            return
        self.delay.custom(self.interaction_delay * 2)

        # Como para a UF BA a nota_fiscal pode conter várias notas separadas por vírgula,
        # extraímos apenas a última nota fiscal para não dar erro na pesquisa do LogTudo.
        nf_search = nota_fiscal.split(',')[-1].strip() if nota_fiscal else ""

        # Preencher campo N.º Doc. Ref.
        self.gui.log(f"Preenchendo Nota Fiscal para pesquisa: {nf_search}")

        try:
            if not self._set_tag("expand_filter.wait_nf_input"):
                return
            locator = self._wait_for_nf_input(page)
            locator.scroll_into_view_if_needed()
            self.delay.custom(self.interaction_delay)

            # Limpar o campo primeiro
            if not self._set_tag("expand_filter.clear_nf"):
                return
            locator.fill('')
            self.delay.custom(self.interaction_delay // 2)

            # Preencher com a nova nota fiscal
            self.gui.log(f"Digitando valor da Nota Fiscal: {nf_search}...")
            if not self._set_tag("expand_filter.fill_nf"):
                return
            locator.fill(nf_search)
            self.gui.log(f"Nota Fiscal preenchida: {nf_search}")
        except Exception as e:
            raise Exception(f"Erro ao preencher nota fiscal: {e}")

        # Limpar filtros residuais que podem restringir a busca da NF.
        filtros_residuais = [
            (
                'input[name="busca_transp_conhecimentoTransporteReais_dtEmissao"]',
                "Data de Emissão",
            ),
            (
                'input[name="busca_transp_conhecimentoTransporteReais_nroConhecimento"]',
                "N.º Conhecimento",
            ),
            (
                'input[name="busca_transp_mercadoriasConhecimento_numNotaFiscal"]',
                "N.º NF-e",
            ),
        ]

        for selector, label in filtros_residuais:
            if not self._set_tag(f"expand_filter.clear_extra:{label}"):
                return

            try:
                fields = page.locator(selector)
                if fields.count() == 0:
                    self.gui.log(f"Campo '{label}' não encontrado no filtro.", level="debug")
                    continue

                field = fields.first
                current_value = field.input_value(timeout=1000).strip()
                if not current_value:
                    self.gui.log(f"Campo '{label}' já está vazio.", level="debug")
                    continue
            except Exception as e:
                self.gui.log(
                    f"Não foi possível ler o campo '{label}' antes de filtrar. Seguindo sem bloquear: {e}",
                    level="warning",
                )
                continue

            try:
                field.fill('')
                self.gui.log(f"Campo '{label}' estava preenchido e foi limpo.")
                self.delay.custom(self.interaction_delay // 2)
            except Exception as e:
                self.gui.log(
                    f"Falha ao limpar campo '{label}' via Playwright. Tentando JavaScript: {e}",
                    level="warning",
                )
                try:
                    cleared = page.evaluate(
                        '''(selector) => {
                            const field = document.querySelector(selector);
                            if (!field) return false;
                            field.value = "";
                            field.dispatchEvent(new Event("input", { bubbles: true }));
                            field.dispatchEvent(new Event("change", { bubbles: true }));
                            return true;
                        }''',
                        selector,
                    )
                    if cleared:
                        self.gui.log(f"Campo '{label}' foi limpo via JavaScript.")
                        self.delay.custom(self.interaction_delay // 2)
                    else:
                        self.gui.log(
                            f"Campo '{label}' não encontrado no fallback JavaScript. Seguindo sem bloquear.",
                            level="warning",
                        )
                except Exception as js_error:
                    self.gui.log(
                        f"Não foi possível limpar campo '{label}'. Seguindo sem bloquear: {js_error}",
                        level="warning",
                    )

        # Garantir que o Período Emissão esteja em "Todos" para não ocultar CT-es com mais de 30 dias.
        if not self._set_tag("expand_filter.set_periodo_todos"):
            return
        self._set_periodo_emissao_todos(page)

        if not self._set_tag("expand_filter.delay_before_filter"):
            return
        self.delay.custom(self.interaction_delay * 2)

        # Clicar em Filtrar
        self.gui.log("Clicando em Filtrar...")
        try:
            filter_selector = 'input[type="submit"][value="Filtrar"]'
            if not self._set_tag("expand_filter.wait_filter_button"):
                return
            filter_btn = page.wait_for_selector(filter_selector, state='visible', timeout=5000)
            if filter_btn:
                page.locator(filter_selector).scroll_into_view_if_needed()
                self.delay.custom(self.interaction_delay)
                if not self._set_tag("expand_filter.click_filter"):
                    return
                page.locator(filter_selector).click(timeout=5000)
                self.gui.log("Botão Filtrar clicado")
        except:
            try:
                # Via JavaScript como fallback
                self.gui.log("Tentando clicar Filtrar via JavaScript...")
                if not self._set_tag("expand_filter.click_filter_js"):
                    return
                page.evaluate('document.querySelector("input[value=\\"Filtrar\\"]").click()')
            except Exception as e:
                raise Exception(f"Erro ao clicar Filtrar: {e}")

        # Aguardar resultados
        self.gui.log("Aguardando resultados da pesquisa...")
        if not self._set_tag("expand_filter.wait_results"):
            return
        self.delay.custom(self.network_delay)
        self.steps.append(f"Pesquisou nota fiscal: {nf_search}")


    def _set_periodo_emissao_todos(self, page):
        """Define o filtro Período Emissão para 'Todos' antes de pesquisar a NF."""
        selector = 'select[name="busca_periodoDtEmissao"]'
        try:
            fields = page.locator(selector)
            if fields.count() == 0:
                self.gui.log("Campo 'Período Emissão' não encontrado no filtro.", level="debug")
                return

            field = fields.first
            current_value = field.input_value(timeout=1000).strip()
            if current_value == "todos":
                self.gui.log("Campo 'Período Emissão' já está em 'Todos'.", level="debug")
                return
        except Exception as e:
            self.gui.log(
                f"Não foi possível ler o campo 'Período Emissão'. Seguindo sem bloquear: {e}",
                level="warning",
            )
            return

        try:
            field.select_option(value="todos")
            self.gui.log("Campo 'Período Emissão' ajustado para 'Todos'.")
            self.delay.custom(self.interaction_delay // 2)
        except Exception as e:
            self.gui.log(
                f"Falha ao ajustar 'Período Emissão' via Playwright. Tentando JavaScript: {e}",
                level="warning",
            )
            try:
                updated = page.evaluate(
                    '''(selector) => {
                        const field = document.querySelector(selector);
                        if (!field) return false;
                        field.value = "todos";
                        field.dispatchEvent(new Event("input", { bubbles: true }));
                        field.dispatchEvent(new Event("change", { bubbles: true }));
                        return field.value === "todos";
                    }''',
                    selector,
                )
                if updated:
                    self.gui.log("Campo 'Período Emissão' ajustado para 'Todos' via JavaScript.")
                    self.delay.custom(self.interaction_delay // 2)
                else:
                    self.gui.log(
                        "Campo 'Período Emissão' não pôde ser ajustado via JavaScript. Seguindo sem bloquear.",
                        level="warning",
                    )
            except Exception as js_error:
                self.gui.log(
                    f"Não foi possível ajustar 'Período Emissão'. Seguindo sem bloquear: {js_error}",
                    level="warning",
                )

    def wait_for_results_and_get_cte(self, page):
        """
        Aguarda resultados da tabela e extrai os dados dela.
        """
        if not self._set_tag("results.wait_table"):
            return {'number': None, 'id': None, 'row': None}
        self.gui.log("Aguardando resultados da tabela...")

        # 1. Aguardar que a tabela de resultados apareça
        try:
            page.wait_for_selector('tbody tr', state='visible', timeout=15000)
            self.gui.log("Tabela de resultados carregada.")
        except Exception as e:
            raise Exception(f"Timeout aguardando tabela de resultados: {e}")

        # 2. Obter dados da linha correta (validando conteúdo)
        self.gui.log("Extraindo dados da linha...")
        try:
            if not self._set_tag("results.extract_row"):
                return {'number': None, 'id': None, 'row': None}
            result = page.evaluate('''() => {
                const rows = Array.from(document.querySelectorAll('tbody tr'));
                let targetRow = null;

                // Procurar linha de dados válida
                for (const row of rows) {
                    if (row.classList.contains('cabec')) continue;

                    const noCell = row.querySelector('td[swni="no"]');
                    if (noCell) {
                        const text = noCell.textContent.trim();
                        // Ignorar cabeçalho
                        if (text && text !== 'N.º' && text !== 'Nº') {
                            targetRow = row;
                            break;
                        }
                    }
                }

                if (!targetRow) {
                    const bodyText = document.body ? document.body.innerText : '';
                    if (bodyText.includes('Nenhum registro encontrado')) {
                        return { error: "Nenhum registro encontrado para a nota fiscal pesquisada" };
                    }
                    // Fallback para segunda linha se existir
                    if (rows.length > 1) targetRow = rows[1];
                    else if (rows.length === 1) targetRow = rows[0];
                    else return { error: "Nenhuma linha de dados válida encontrada" };
                }

                const noCellElement = targetRow.querySelector('td[swni="no"]');
                const cteNumber = noCellElement ? noCellElement.textContent.trim() : null;

                const checkboxElement = targetRow.querySelector('input[type="checkbox"][name="id"]');
                const checkboxId = checkboxElement ? checkboxElement.value : null;

                const talaoElement = targetRow.querySelector('td[swni="talao"]');
                const talaoValue = talaoElement ? talaoElement.textContent.trim() : null;

                const clienteElement = targetRow.querySelector('td[swni="cliente__nome"]');
                const clienteValue = clienteElement ? clienteElement.textContent.trim() : null;

                const dataElement = targetRow.querySelector('td[swni="data_de_emissao"]');
                const dataValue = dataElement ? dataElement.textContent.trim() : null;

                return {
                    cteNumber: cteNumber,
                    checkboxId: checkboxId,
                    talao: talaoValue,
                    cliente: clienteValue,
                    data: dataValue,
                    error: null
                };
            }''')
        except Exception as e:
            raise Exception(f"Erro ao extrair dados da linha via page.evaluate: {str(e)}")

        # Validar resultado
        if result.get('error'):
            raise Exception(f"Erro ao processar linha no JS: {result['error']}")

        cte_number = result.get('cteNumber')
        checkbox_id = result.get('checkboxId')

        if not cte_number or cte_number == '':
            raise Exception("Não foi possível encontrar número CT-e na linha (td[swni='no'] vazio)")

        # Validação extra para garantir que não pegamos o cabeçalho
        if cte_number in ['N.º', 'Nº', 'No', 'Numero']:
             raise Exception(f"Erro: O valor extraído parece ser um cabeçalho: '{cte_number}'")

        if not checkbox_id or checkbox_id == '':
            raise Exception("Não foi possível encontrar ID do checkbox na linha")

        self.row_checkbox_id = checkbox_id

        self.gui.log(f"✓ CT-e extraído: {cte_number}")
        self.gui.log(f"✓ ID da linha guardado: {checkbox_id}")
        self.gui.log(f"  - Talão: {result.get('talao', 'N/A')}")
        self.gui.log(f"  - Cliente: {result.get('cliente', 'N/A')}")
        self.gui.log(f"  - Data: {result.get('data', 'N/A')}")
        self.steps.append(f"CT-e obtido: {cte_number} (ID: {checkbox_id})")

        return {'number': cte_number, 'id': checkbox_id, 'row': None}
