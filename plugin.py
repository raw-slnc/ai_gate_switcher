# -*- coding: utf-8 -*-
import os
import sys

from qgis.core import QgsProject, QgsSettings
from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (QDialog, QLabel, QMenu, QToolButton,
                                 QVBoxLayout)

try:  # QGIS 4 (Qt6)
    from qgis.PyQt.QtGui import QAction
except ImportError:  # QGIS 3 (Qt5)
    from qgis.PyQt.QtWidgets import QAction

from . import gate, i18n, mcp
from .dock import GateDock, GatePanel, can_switch, not_set_up
from .i18n import tr

_MENU = 'AI Gate Switcher'
_WINDOW_KEY = 'ai_gate_switcher/separate_window'
_GEOMETRY_KEY = 'ai_gate_switcher/window_geometry'


class AiGateSwitcherPlugin:

    def __init__(self, iface):
        self.iface = iface
        self.translator = None
        self.action = None
        self.menu = None
        self.mode_action = None
        self.button = None
        self._button_action = None
        self.panel = None
        self.dock = None
        self.dialog = None
        self.badge = None
        self._timer = None
        self._guard = None
        self._warned = False

    def initGui(self):
        self.translator = i18n.install()  # before any text is made
        icon = QIcon(os.path.join(os.path.dirname(__file__),
                                  'icon-yinyang.svg'))
        self.action = QAction(icon, 'AI Gate Switcher',
                              self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.triggered.connect(self._toggle)
        self.iface.addPluginToMenu(_MENU, self.action)

        # the icon opens the panel, the arrow next to it switches the mode
        self.menu = QMenu(self.iface.mainWindow())
        self.menu.setToolTipsVisible(True)
        self.mode_action = self.menu.addAction('')
        self.mode_action.triggered.connect(self._switch_from_menu)
        self.menu.aboutToShow.connect(self._update_menu)
        self.button = QToolButton()
        self.button.setDefaultAction(self.action)
        self.button.setMenu(self.menu)
        self.button.setPopupMode(
            QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self._button_action = self.iface.addToolBarWidget(self.button)

        # always visible while AI mode is on, even with the dock closed
        self.badge = QLabel(self.iface.mainWindow())
        self.badge.hide()
        self.iface.mainWindow().statusBar().addPermanentWidget(self.badge)

        # layer changes arrive in bursts: refresh once
        self._timer = QTimer(self.iface.mainWindow())
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._refresh)

        project = QgsProject.instance()
        for signal in (project.layersAdded, project.layersRemoved,
                       project.readProject, project.cleared):
            signal.connect(self._schedule)
        manager = project.layoutManager()
        for signal in (manager.layoutAdded, manager.layoutRemoved,
                       manager.layoutRenamed):
            signal.connect(self._schedule)

        self.panel = GatePanel(self.iface, self._show_state,
                               self._set_window_mode)
        # the last used form is restored, but nothing opens by itself
        if QgsSettings().value(_WINDOW_KEY, False, type=bool):
            self.panel.chk_window.blockSignals(True)
            self.panel.chk_window.setChecked(True)
            self.panel.chk_window.blockSignals(False)
            self._create_dialog()
        else:
            self._create_dock()
            self.dock.hide()

        # normal mode of a gated project never stays connected
        # (auto start, manual start)
        self._guard = QTimer(self.iface.mainWindow())
        self._guard.setInterval(1000)
        self._guard.timeout.connect(self.guard)
        self._guard.start()

    def unload(self):
        project = QgsProject.instance()
        for signal in (project.layersAdded, project.layersRemoved,
                       project.readProject, project.cleared):
            signal.disconnect(self._schedule)
        manager = project.layoutManager()
        for signal in (manager.layoutAdded, manager.layoutRemoved,
                       manager.layoutRenamed):
            signal.disconnect(self._schedule)
        self._guard.stop()
        self._timer.stop()
        # delete now: when QGIS is closing, "later" may never come and the
        # widgets without a parent then crash on the way out
        dialog, dock = self.dialog, self.dock
        self._remove_dialog()
        self._remove_dock()
        for widget in (self.panel, dialog, dock):
            if widget is not None and not sip.isdeleted(widget):
                sip.delete(widget)
        self.panel = None
        self.iface.mainWindow().statusBar().removeWidget(self.badge)
        self.badge.deleteLater()
        self.iface.removePluginMenu(_MENU, self.action)
        self.iface.removeToolBarIcon(self._button_action)
        self.menu.deleteLater()
        i18n.remove(self.translator)

    # --- dock / separate window -------------------------------------------

    def _create_dock(self):
        self.dock = GateDock(self.iface.mainWindow())
        self.dock.setWidget(self.panel)
        self.panel.show()
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                                 self.dock)
        self.dock.visibilityChanged.connect(self.action.setChecked)

    def _remove_dock(self):
        if self.dock is None:
            return
        self.dock.visibilityChanged.disconnect(self.action.setChecked)
        self.panel.setParent(None)
        self.iface.removeDockWidget(self.dock)
        self.dock.deleteLater()
        self.dock = None

    def _create_dialog(self):
        flags = Qt.WindowType.Window
        if sys.platform == 'darwin':
            # otherwise the window opens in its own full screen space when
            # QGIS is full screen
            flags = (Qt.WindowType.Window
                     | Qt.WindowType.CustomizeWindowHint
                     | Qt.WindowType.WindowTitleHint
                     | Qt.WindowType.WindowSystemMenuHint
                     | Qt.WindowType.WindowMinMaxButtonsHint
                     | Qt.WindowType.WindowCloseButtonHint)
        self.dialog = QDialog(None, flags)
        self.dialog.setObjectName('AiGateSwitcherWindow')
        self.dialog.setWindowTitle('AI Gate Switcher')
        # shown by the OS when switching windows; PNG needs no image plugin
        self.dialog.setWindowIcon(
            QIcon(os.path.join(os.path.dirname(__file__), 'icon-yinyang.png')))
        box = QVBoxLayout(self.dialog)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.panel)
        self.panel.show()
        geometry = QgsSettings().value(_GEOMETRY_KEY, None)
        if geometry:
            self.dialog.restoreGeometry(geometry)
        else:
            self.dialog.resize(360, 520)
        self.dialog.finished.connect(self._on_dialog_finished)

    def _remove_dialog(self):
        if self.dialog is None:
            return
        QgsSettings().setValue(_GEOMETRY_KEY, self.dialog.saveGeometry())
        self.dialog.finished.disconnect(self._on_dialog_finished)
        self.dialog.layout().removeWidget(self.panel)
        self.panel.setParent(None)
        self.dialog.hide()
        self.dialog.deleteLater()
        self.dialog = None

    def _set_window_mode(self, separate):
        QgsSettings().setValue(_WINDOW_KEY, separate)
        # the check box lives in the panel being moved: move it afterwards
        QTimer.singleShot(0, lambda: self._move_panel(separate))

    def _move_panel(self, separate):
        if separate:
            self._remove_dock()
            if self.dialog is None:
                self._create_dialog()
        else:
            self._remove_dialog()
            if self.dock is None:
                self._create_dock()
        self._show()

    def _show(self):
        if self.dialog is not None:
            self.dialog.show()
            self.dialog.raise_()
            self.dialog.activateWindow()
        else:
            self.dock.show()
            self.dock.raise_()
        self.action.setChecked(True)
        self.panel.refresh()

    def _on_dialog_finished(self, *_args):
        QgsSettings().setValue(_GEOMETRY_KEY, self.dialog.saveGeometry())
        self.action.setChecked(False)

    # ----------------------------------------------------------------------

    def guard(self):
        if (self.panel.switching or not gate.is_guarded()
                or not mcp.needs_block()):
            self._warned = False
            return
        blocked = mcp.block()
        if blocked or not self._warned:
            self.iface.messageBar().pushWarning(
                'AI Gate Switcher',
                tr('Normal mode: MCP was stopped and disabled.') if blocked
                else tr('An MCP plugin could not be disabled. '
                        'Stop it by hand.'))
        self._warned = not blocked
        self.panel.refresh()

    def _update_menu(self):
        ready = can_switch()
        self.mode_action.setText(
            tr('Switch to normal mode') if gate.is_ai_mode()
            else tr('Switch to AI mode'))
        self.mode_action.setEnabled(ready)
        self.mode_action.setToolTip('' if ready else not_set_up())

    def _switch_from_menu(self):
        # let the menu close before the project is reloaded
        QTimer.singleShot(0, self.panel.switch_mode)

    def _toggle(self, checked):
        if checked:
            self._show()
        elif self.dialog is not None:
            self.dialog.close()
        else:
            self.dock.hide()

    def _schedule(self, *_args):
        self._timer.start()

    def _refresh(self):
        self.panel.refresh()

    def _show_state(self, ai_mode, violations, managed):
        self._update_menu()
        if not ai_mode and not managed:
            self.badge.hide()
            return
        if not ai_mode:
            color, text = '', tr('Normal mode')
        elif violations:
            color, text = '#c00000', tr('AI mode (check)')
        else:
            color, text = '#e07800', tr('AI mode')
        self.badge.setText(text)
        self.badge.setStyleSheet(
            'background:%s;color:white;padding:0 8px;font-weight:bold;' % color
            if color else 'padding:0 8px;')
        self.badge.show()
