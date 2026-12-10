import unittest

from core.automation.nota_fiscal.step_search import NotaFiscalStepSearchMixin
from core.automation.login_workflow import LoginWorkflow


NF_SELECTOR = 'input[name="busca_nDoc"]'


class _Delay:
    def custom(self, _milliseconds):
        pass

    def page_load(self):
        pass


class _Gui:
    def __init__(self):
        self.messages = []

    def log(self, message, level="info"):
        self.messages.append((level, message))


class _Locator:
    def __init__(self, page, selector):
        self.page = page
        self.selector = selector

    def scroll_into_view_if_needed(self):
        pass

    def fill(self, value):
        self.page.filled_values.append(value)


class _Page:
    def __init__(self, *, input_visible=False, filter_class="rg-busca-rapida"):
        self.url = "https://logtudo.e-login.net/versoes/versao5.0/rotinas/c.php?id=trans_conhecimento&menu=s"
        self.input_visible = input_visible
        self.filter_class = filter_class
        self.clicked = []
        self.filled_values = []

    def wait_for_load_state(self, *_args, **_kwargs):
        pass

    def wait_for_selector(self, selector, state="visible", timeout=None):
        if selector == NF_SELECTOR and state == "visible" and not self.input_visible:
            raise TimeoutError(f"timeout={timeout}")
        return object()

    def evaluate(self, script, *args):
        if "classList.contains('rg-busca-rapida-close')" in script:
            return "rg-busca-rapida-close" in self.filter_class
        if "filterClass" in script:
            return {
                "filterPresent": True,
                "filterClass": self.filter_class,
                "inputPresent": True,
                "inputVisible": self.input_visible,
                "loginVisible": False,
            }
        return None

    def is_visible(self, selector):
        if selector == NF_SELECTOR:
            return self.input_visible
        return selector == "div.rg-busca-rapida i.fa-chevron-up"

    def click(self, selector, force=False):
        self.clicked.append((selector, force))
        self.input_visible = True

    def locator(self, selector):
        return _Locator(self, selector)


class _Workflow(NotaFiscalStepSearchMixin):
    def __init__(self):
        self.delay = _Delay()
        self.gui = _Gui()
        self.interaction_delay = 1
        self.network_delay = 1
        self.steps = []

    def _set_tag(self, _tag):
        return True


class NotaFiscalSearchResilienceTests(unittest.TestCase):
    def test_expands_when_input_is_hidden_even_without_closed_class(self):
        workflow = _Workflow()
        page = _Page(input_visible=False, filter_class="rg-busca-rapida")

        workflow.expand_filter_and_search(page, "139618")

        self.assertIn(("div.rg-busca-rapida i.fa-chevron-up", True), page.clicked)
        self.assertEqual(page.filled_values[:2], ["", "139618"])

    def test_missing_input_error_reports_page_state(self):
        workflow = _Workflow()
        page = _Page(input_visible=False, filter_class="rg-busca-rapida unexpected")
        page.is_visible = lambda _selector: False

        with self.assertRaisesRegex(Exception, "url=.*filterClass=.*inputVisible"):
            workflow.expand_filter_and_search(page, "139618")


class _UnauthenticatedPage:
    url = "https://logtudo.e-login.net/"

    def wait_for_selector(self, selector, state="visible", timeout=None):
        if selector == 'input[name="usuario"]' and state == "hidden":
            raise TimeoutError("campo de usuário continuou visível")
        if selector == 'i.fas.fa-chevron-down.chevronicon':
            raise TimeoutError("menu autenticado ausente")
        return object()

    def wait_for_url(self, *_args, **_kwargs):
        raise TimeoutError("URL não mudou")

    def wait_for_load_state(self, *_args, **_kwargs):
        pass

    def is_visible(self, selector):
        return selector == 'input[name="usuario"]'


class LoginVerificationTests(unittest.TestCase):
    def test_rejects_login_without_authenticated_page_evidence(self):
        workflow = LoginWorkflow(_Delay(), _Gui(), error_handler=None)

        with self.assertRaisesRegex(Exception, "não foi confirmada"):
            workflow.wait_for_login_complete(_UnauthenticatedPage())


if __name__ == "__main__":
    unittest.main()
