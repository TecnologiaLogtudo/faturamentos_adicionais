import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.automation.error_handler_workflow import ErrorHandlerWorkflow
from core.automation.login_workflow import LoginWorkflow


class _DummyGui:
    def __init__(self):
        self.logs = []

    def log(self, message, level="info"):
        self.logs.append((level, message))


class _DummyDelay:
    def custom(self, _ms):
        pass

    def page_load(self):
        pass


class LoginAndRecoveryTests(unittest.TestCase):
    def test_wait_for_login_complete_accepts_area_trabalho_url(self):
        gui = _DummyGui()
        wf = LoginWorkflow(_DummyDelay(), gui, MagicMock())
        page = MagicMock()

        def fake_wait_for_url(predicate, timeout=0):
            url = "https://logtudo.e-login.net/versoes/versao5.0/rotinas_estrutura/area_trabalho/index.php?message_collection_id=123"
            if not predicate(url):
                raise AssertionError("area_trabalho URL deveria ser reconhecida como autenticada")

        page.wait_for_url.side_effect = fake_wait_for_url

        wf.wait_for_login_complete(page)
        page.wait_for_selector.assert_not_called()

    def test_wait_for_login_complete_includes_portal_error_message(self):
        gui = _DummyGui()
        wf = LoginWorkflow(_DummyDelay(), gui, MagicMock())
        page = MagicMock()
        page.wait_for_url.side_effect = TimeoutError("timeout")
        page.wait_for_selector.side_effect = TimeoutError("timeout")
        page.url = "https://logtudo.e-login.net/?message_collection_id=msg_123"
        page.is_visible.return_value = True
        page.evaluate.return_value = "Sua sessão expirou"

        with self.assertRaises(Exception) as ctx:
            wf.wait_for_login_complete(page)

        self.assertIn("portalMsg=Sua sessão expirou", str(ctx.exception))
        self.assertIn("loginVisible=True", str(ctx.exception))

    def test_wait_for_submit_button_prioritizes_botao_submit(self):
        gui = _DummyGui()
        wf = LoginWorkflow(_DummyDelay(), gui, MagicMock())
        page = MagicMock()
        expected_btn = MagicMock()
        page.wait_for_selector.return_value = expected_btn

        btn = wf.wait_for_submit_button(page)

        self.assertIs(btn, expected_btn)
        page.wait_for_selector.assert_called_once_with("#botaoSubmit", state="visible", timeout=3000)

    def test_handle_recovery_closes_extra_pages_and_clears_cookies(self):
        gui = _DummyGui()
        handler = ErrorHandlerWorkflow(gui, _DummyDelay())

        main_page = MagicMock()
        main_page.is_visible.return_value = True
        extra_page = MagicMock()
        context = MagicMock()
        context.pages = [main_page, extra_page]
        main_page.context = context

        login_wf = MagicMock()
        settings = {"username": "vania", "password": "secret"}

        handler.handle_recovery(main_page, login_wf, settings)

        extra_page.close.assert_called_once()
        main_page.close.assert_not_called()
        context.clear_cookies.assert_called_once()
        login_wf.execute.assert_called_once_with(main_page, settings)


if __name__ == "__main__":
    unittest.main()
