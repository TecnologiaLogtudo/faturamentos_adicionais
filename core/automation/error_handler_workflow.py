
from playwright.sync_api import Page, expect
from core.automation.login_workflow import LoginWorkflow


class ErrorHandlerWorkflow:
    def __init__(self, gui, delay):
        self.gui = gui
        self.delay = delay

    def _logout(self, page: Page):
        """
        Handles errors by logging out and preparing for a restart with the next fiscal note.
        - Clicks on the user menu to open the dropdown.
        - Clicks on 'Sair' to log out.
        - Waits for the session to be finalized and the login page to load.
        """
        try:
            self.gui.log("An error occurred. Initiating logout and restart procedure.", level='warning')

            # Se a sessão já expirou, não existe menu de usuário para abrir.
            if page.is_visible('input[name="usuario"]'):
                self.gui.log(
                    "Página de login já está visível; logout não é necessário.",
                    level='warning',
                )
                return

            # Open user menu dropdown
            dropdown_selector = 'i.fas.fa-chevron-down.chevronicon'
            self.gui.log("Opening user menu...")
            page.locator(dropdown_selector).click(timeout=5000)
            page.wait_for_timeout(1000)

            # Click on 'Sair' to logout
            logout_selector = 'p.regular-small-text:has-text("Sair")'
            self.gui.log("Clicking 'Sair' to log out...")
            page.locator(logout_selector).click(timeout=5000)

            # Wait for the login page to be rendered by checking for the username field
            self.gui.log("Waiting for logout to complete and login page to appear.")
            expect(page.locator('input[name="usuario"]')).to_be_visible(timeout=60000)
            self.gui.log("Logout successful. Ready to restart.", level='success')

        except Exception as e:
            current_url = getattr(page, 'url', 'desconhecida')
            self.gui.log(
                "Não foi possível concluir o logout pelo menu; "
                f"url={current_url}; erro={e}",
                level='warning',
            )
            raise

    def _cleanup_context_session(self, page: Page):
        """Fecha abas secundárias e limpa cookies antes de reautenticar."""
        context = getattr(page, 'context', None)
        if not context:
            return

        try:
            for extra_page in list(getattr(context, 'pages', []) or []):
                if extra_page is not page:
                    try:
                        extra_page.close()
                    except Exception:
                        pass
        except Exception as e:
            self.gui.log(f"Aviso ao fechar abas extras na recuperação: {e}", level='warning')

        try:
            context.clear_cookies()
        except Exception as e:
            self.gui.log(f"Aviso ao limpar cookies na recuperação: {e}", level='warning')

    def handle_recovery(self, page: Page, login_workflow: LoginWorkflow, login_settings: dict):
        self.gui.log("Starting error recovery process...", level='info')
        try:
            self._logout(page)
        except Exception:
            # O próprio fluxo de login navega para uma URL conhecida. Uma
            # alteração no seletor do menu não deve impedir essa tentativa.
            self.gui.log(
                "Prosseguindo com a recuperação pela URL de login conhecida.",
                level='warning',
            )

        self._cleanup_context_session(page)
        self.gui.log("Attempting to log back in...", level='info')
        login_workflow.execute(page, login_settings)
        self.gui.log("Login re-established successfully.", level='success')
