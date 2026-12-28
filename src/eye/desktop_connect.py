"""Connect eye to AI programs from the settings. The window mixes these actions in."""

from PySide6.QtCore import QStringListModel, Qt, QTimer
from PySide6.QtWidgets import QApplication, QCompleter, QFileDialog

from . import clients, llms, sites

# Name, and what to do after connecting.
CLIENTS = {
    "claude-code": ("Claude Code", "Start a new session in it", "Начните в нём новый сеанс"),
    "cursor": ("Cursor", "Restart it", "Перезапустите его"),
    "vscode": (
        "VS Code",
        "Open the folder in it and start eye in the list of MCP servers",
        "Откройте в нём эту папку и запустите eye в списке серверов MCP",
    ),
}


class Connect:
    """Uses the window's background jobs and messages."""

    def link_client(self, name):
        if "connect" in self.jobs:
            return
        folder = None
        if name == "vscode":
            title = self.t("Choose the folder of your project", "Выберите папку проекта")
            folder = QFileDialog.getExistingDirectory(self, title)
            if not folder:
                return
        label, en, ru = CLIENTS[name]

        def done(_):
            self.linked.add(name)
            self.toast.say(f"{label}: " + self.t(f"connected. {en}", f"подключено. {ru}"))

        self.trouble = []
        self.start("connect", lambda: clients.setup(name, folder=folder), done, self.fail)

    def copy_entry(self):
        """The same entry for a program that eye does not know."""

        def done(text):
            QApplication.clipboard().setText(text)
            self.toast.say(
                self.t(
                    "Copied. Paste it into the MCP settings of your program",
                    "Скопировано. Вставьте в настройки MCP своей программы",
                )
            )

        if "connect" not in self.jobs:
            self.trouble = []
            self.start("connect", lambda: clients.setup("cursor", True), done, self.fail)

    # Known sites after docs:

    def build_sites(self):
        self.sites = QCompleter(QStringListModel([], self), self)
        self.sites.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self.sites.setMaxVisibleItems(8)
        self.sites.popup().setObjectName("sites")
        # The words of the question follow the site.
        self.sites.activated.connect(
            lambda text: QTimer.singleShot(0, lambda: self.query.setText(text + " "))
        )
        self.query.textEdited.connect(self.offer_sites)

    def offer_sites(self, text):
        """Only docs: opens the list, so an ordinary query is never disturbed."""
        part = text.removeprefix(llms.PREFIX).casefold()
        found = [llms.PREFIX + site for site in sites.SITES if part in site]
        if not text.startswith(llms.PREFIX) or " " in text or text in found:
            found = []
        self.query.setCompleter(self.sites if found else None)
        if found:
            self.sites.model().setStringList(found)
            self.sites.complete()

    def begin(self, text):
        """Put the start of an address into the top bar and let the user finish it."""
        self.query.setText(text)
        self.query.setFocus(Qt.FocusReason.OtherFocusReason)
        self.offer_sites(text)
