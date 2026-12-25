"""Native fields and confirmations confined to the Anki pane."""
from pathlib import Path
import re

from PySide6.QtCore import QDir, QEventLoop, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFileSystemModel, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QTreeView, QVBoxLayout, QWidget,
)
import shiboken6


def color(appearance, key, fallback):
    raw = appearance.get(key, '')
    rgb = re.fullmatch(r'rgb\((\d+),\s*(\d+),\s*(\d+)\)', raw)
    value = QColor(*map(int, rgb.groups())) if rgb else QColor.fromString(raw)
    return value.name() if value.isValid() else fallback


class _InlineSurface(QFrame):
    def __init__(self, parent, appearance):
        super().__init__(parent)
        self.setObjectName('anki-inline-prompt')
        self.present = False
        self.initial = None
        self.set_appearance(appearance)

    def set_appearance(self, appearance):
        if appearance.get('xp'):
            self.setStyleSheet("""
                QFrame#anki-inline-prompt { background:#ece9d8; border:none }
                QWidget { color:black; background:transparent; font-family:Tahoma,"Liberation Sans"; font-size:12px }
                QLineEdit,QTreeView { border:1px solid #7f9db9; background:white; padding:3px;
                    selection-background-color:#316ac5; selection-color:white }
                QPushButton { padding:4px 10px; border:1px solid #003c74; border-radius:3px;
                    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 white,stop:0.5 #f6f6f2,stop:1 #dedbc9) }
                QPushButton:focus,QPushButton#primary { border:2px solid #5a98ea; padding:3px 9px }
                QPushButton:hover { border:2px solid #ffb636; padding:3px 9px }
                QPushButton:pressed { background:#d5d2c6 }
                QPushButton:disabled { color:#aca899; border-color:#c9c7ba }
                QTreeView::item { padding:3px }
                QTreeView::item:selected { color:white; background:#316ac5 }
            """)
            return
        night = appearance.get('night', True)
        panel = color(appearance, 'panel', '#1d1e24' if night else '#fffaf2')
        fg = color(appearance, 'definition', '#f6f6fa' if night else '#251e19')
        accent = color(appearance, 'accent', '#a9b5f4' if night else '#624738')
        on = color(appearance, 'on', '#201822' if night else '#fffaf2')
        line = '#65' + fg[1:]
        # Editor confirmations cover other controls. The sign-in form and
        # file chooser occupy their own space over the dictionary background.
        bg = panel if hasattr(self.parentWidget(), 'question') else 'transparent'
        self.setStyleSheet(f"""
            QFrame#anki-inline-prompt {{ background: {bg}; border: none }}
            QWidget {{ color: {fg}; background: transparent; font-size: 15px }}
            QLineEdit, QPushButton {{ border: 1px solid {line}; border-radius: 6px; padding: 8px 10px }}
            QLineEdit {{ background: #80{panel[1:]}; selection-background-color: {accent}; selection-color: {on} }}
            QLineEdit:focus, QPushButton:hover, QPushButton:focus {{ border: 1px solid {accent}; color: {accent} }}
            QPushButton#primary {{ color: {on}; background: {accent}; font-weight: bold }}
            QTreeView::item {{ padding: 5px 4px }}
            QTreeView::item:selected {{ color: {on}; background: {accent} }}
        """)

    def set_present(self, visible, duration=0):
        if self.present != visible:
            self.present = visible
            self.setVisible(visible)
            if visible and self.initial:
                self.initial.setFocus()

    def shutdown(self):
        pass


class PackagePicker(_InlineSurface):
    """An .apkg file picker that never requests a system file dialog."""
    chosen = Signal(str)

    def __init__(self, parent, appearance):
        super().__init__(parent, appearance)
        column = QVBoxLayout(self)
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setAccessibleName('Folder or .apkg path')
        self.path.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        up = QPushButton('Up')
        home = QPushButton('Home')
        row.addWidget(home)
        row.addWidget(up)
        row.addWidget(self.path, 1)
        column.addLayout(row)
        self.files = QFileSystemModel(self)
        self.files.setReadOnly(True)
        self.files.setFilter(QDir.Filter.Files | QDir.Filter.AllDirs | QDir.Filter.NoDotAndDotDot)
        self.files.setNameFilters(['*.apkg'])
        self.files.setNameFilterDisables(False)
        self.tree = QTreeView()
        self.tree.setModel(self.files)
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.setHeaderHidden(True)
        for i in (1, 2, 3):
            self.tree.setColumnHidden(i, True)
        column.addWidget(self.tree, 1)
        self.info = QLabel('Choose an Anki deck package (.apkg).')
        actions = QHBoxLayout()
        actions.addWidget(self.info, 1)
        self.info.setWordWrap(True)
        cancel = QPushButton('Cancel')
        submit = QPushButton('Import')
        submit.setObjectName('primary')
        actions.addWidget(cancel)
        actions.addWidget(submit)
        column.addLayout(actions)
        downloads = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self.navigate(Path(downloads) if downloads and Path(downloads).is_dir() else Path.home())
        self.tree.clicked.connect(lambda index: self.path.setText(self.files.filePath(index)))
        self.tree.activated.connect(lambda index: self.navigate(Path(self.files.filePath(index))))
        home.clicked.connect(lambda: self.navigate(Path.home()))
        up.clicked.connect(lambda: self.navigate(self.folder.parent))
        cancel.clicked.connect(lambda: self.chosen.emit(''))
        submit.clicked.connect(self.submit)
        self.path.returnPressed.connect(self.submit)
        self.initial = self.path

    def submit(self):
        self.navigate(Path(self.path.text()).expanduser())

    def navigate(self, path):
        if path.is_dir():
            self.folder = path.absolute()
            self.path.setText(str(self.folder))
            self.tree.setRootIndex(self.files.setRootPath(str(self.folder)))
        elif path.suffix.lower() == '.apkg' and path.is_file():
            self.chosen.emit(str(path.absolute()))
        else:
            self.info.setText('Select an existing folder or .apkg file.')

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.chosen.emit('')
        else:
            super().keyPressEvent(event)


class InlinePrompt(_InlineSurface):
    """No top-level windows, WebChannel, stored passwords or modal app grabs."""

    answered = Signal(object)

    def __init__(self, parent, spec, appearance):
        super().__init__(parent, appearance)
        self.done = False
        self.spec = spec
        self.login = spec.get('kind') == 'login'
        column = QVBoxLayout(self)
        column.setContentsMargins(10, 10, 10, 10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        column.addWidget(scroll)
        row = QHBoxLayout(inner)
        row.addStretch()
        fields = QWidget()
        fields.setMaximumWidth(530)
        layout = QVBoxLayout(fields)
        layout.setSpacing(12)
        row.addWidget(fields, 1)
        row.addStretch()
        layout.addStretch()
        for key in ('title', 'text'):
            if spec.get(key):
                label = QLabel()
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                label.setText(spec[key])
                if key == 'title':
                    label.setStyleSheet('font-size: 19px; font-weight: bold')
                else:
                    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    label.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
                layout.addWidget(label)
        self.initial = None
        if self.login:
            self.email = QLineEdit()
            service = spec.get('service', 'AnkiWeb')
            username = 'Username or email' if service == 'AnkiHub' else 'Email address'
            self.email.setPlaceholderText(username)
            self.email.setAccessibleName(service + ' ' + username.lower())
            self.password = QLineEdit()
            self.password.setPlaceholderText('Password')
            self.password.setAccessibleName(service + ' password')
            self.password.setEchoMode(QLineEdit.EchoMode.Password)
            for field in (self.email, self.password):
                field.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
                layout.addWidget(field)
            self.initial = self.email
            self.email.returnPressed.connect(self.password.setFocus)
            self.password.returnPressed.connect(lambda: self.answer(1))
        actions = QHBoxLayout()
        actions.addStretch()
        buttons = spec.get('buttons', ['Cancel', 'Log in'])
        for index, title in enumerate(buttons):
            button = QPushButton(title.replace('&', '&&'))
            if self.login and index == 1:
                button.setObjectName('primary')
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, i=index: self.answer(i))
            actions.addWidget(button)
            if self.initial is None or (not self.login and index == spec.get('cancel')):
                self.initial = button
        layout.addLayout(actions)
        layout.addStretch()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.answer(self.spec.get('cancel', 0))
            event.accept()
        else:
            super().keyPressEvent(event)

    def answer(self, index):
        if self.done:
            return
        result = dict(id=self.spec.get('id'), choice=index)
        if self.login and index == 1:
            if not self.email.text().strip() or not self.password.text():
                (self.email if not self.email.text().strip() else self.password).setFocus()
                return
            result.update(email=self.email.text().strip(), password=self.password.text())
        self.done = True
        self.shutdown()
        self.answered.emit(result)

    def shutdown(self):
        if self.login:
            self.password.clear()
            self.email.clear()


def editor_confirmation(view, text, confirm):
    """Resolve Anki's synchronous JS confirm/alert inside the editor column."""
    if view.question is not None or view.stopped:
        return False
    spec = dict(text=text, buttons=['Cancel', 'OK'] if confirm else ['OK'])
    prompt = view.question = InlinePrompt(view, spec, view.appearance)
    prompt.setGeometry(view.rect())
    loop = QEventLoop()
    prompt.answered.connect(lambda answer: loop.exit(answer['choice']))
    prompt.destroyed.connect(loop.quit)
    prompt.set_present(True)
    prompt.raise_()
    accepted = loop.exec() == 1
    if shiboken6.isValid(view):
        view.question = None
    if shiboken6.isValid(prompt):
        prompt.hide()
        prompt.deleteLater()
    return accepted
