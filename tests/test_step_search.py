import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.automation.nota_fiscal_workflow import NotaFiscalWorkflow


class DummyGui:
    def __init__(self):
        self.logs = []

    def log(self, message, level="info"):
        self.logs.append((level, message))


class DummyDelay:
    def custom(self, ms):
        pass


class DummyErrorHandler:
    pass


def _make_workflow():
    wf = NotaFiscalWorkflow(DummyDelay(), DummyGui(), DummyErrorHandler())
    wf.network_delay = 10
    wf.interaction_delay = 10
    wf.typing_delay = 10
    return wf


def _make_mock_page(periodo_value="30", select_raises=False):
    page = MagicMock()
    page.evaluate.return_value = {"filterPresent": True, "inputVisible": True}

    nf_locator = MagicMock()
    nf_locator.count.return_value = 1

    empty_locator = MagicMock()
    empty_locator.count.return_value = 1
    empty_locator.first.input_value.return_value = ""

    periodo_field = MagicMock()
    periodo_field.input_value.return_value = periodo_value
    if select_raises:
        periodo_field.select_option.side_effect = RuntimeError("select failed")

    periodo_locator = MagicMock()
    periodo_locator.count.return_value = 1
    periodo_locator.first = periodo_field

    filter_btn_locator = MagicMock()
    page.wait_for_selector.return_value = MagicMock()

    def locator_side_effect(selector):
        if selector == 'input[name="busca_nDoc"]':
            return nf_locator
        if selector == 'select[name="busca_periodoDtEmissao"]':
            return periodo_locator
        if selector == 'input[type="submit"][value="Filtrar"]':
            return filter_btn_locator
        return empty_locator

    page.locator.side_effect = locator_side_effect
    return page, nf_locator, periodo_field


def test_expand_filter_sets_periodo_emissao_to_todos():
    wf = _make_workflow()
    page, nf_locator, periodo_field = _make_mock_page(periodo_value="30")

    wf.expand_filter_and_search(page, "139618")

    nf_locator.fill.assert_any_call("139618")
    periodo_field.select_option.assert_called_once_with(value="todos")


def test_expand_filter_skips_select_when_already_todos():
    wf = _make_workflow()
    page, _, periodo_field = _make_mock_page(periodo_value="todos")

    wf.expand_filter_and_search(page, "139618")

    periodo_field.select_option.assert_not_called()


def test_expand_filter_uses_js_fallback_when_select_option_fails():
    wf = _make_workflow()
    page, _, periodo_field = _make_mock_page(periodo_value="30", select_raises=True)
    page.evaluate.side_effect = [
        {"filterPresent": True, "inputVisible": True},
        {"filterPresent": True, "inputVisible": True},
        True,
    ]

    wf.expand_filter_and_search(page, "139618")

    periodo_field.select_option.assert_called_once_with(value="todos")
    assert page.evaluate.call_count == 3


def test_expand_filter_opens_collapsed_filter_even_when_input_visible():
    wf = _make_workflow()
    page, nf_locator, periodo_field = _make_mock_page(periodo_value="30")
    page.evaluate.return_value = {
        "filterPresent": True,
        "filterClosed": True,
        "inputVisible": True,
        "loginVisible": False,
    }
    page.is_visible.return_value = True

    wf.expand_filter_and_search(page, "140133")

    page.click.assert_any_call('div.rg-busca-rapida i.fa-chevron-up', force=True)
    nf_locator.fill.assert_any_call("140133")
    periodo_field.select_option.assert_called_once_with(value="todos")


def test_wait_for_results_raises_clear_error_when_no_records_found():
    wf = _make_workflow()
    page = MagicMock()
    page.evaluate.return_value = {
        "error": "Nenhum registro encontrado para a nota fiscal pesquisada"
    }

    with pytest.raises(Exception, match="Nenhum registro encontrado"):
        wf.wait_for_results_and_get_cte(page)
