# -*- coding: utf-8 -*-
import os

import qgis.utils
from qgis.core import QgsLayerTree, QgsPrintLayout, QgsProject
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QDockWidget, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout,
    QWidget)

from . import gate, mcp
from .i18n import tr

_ID_ROLE = Qt.ItemDataRole.UserRole
_PATH_ROLE = Qt.ItemDataRole.UserRole + 1
_TITLE = 'AI Gate Switcher'


def not_set_up():
    return tr('Register your MCP plugin on the "MCP" tab to switch.')


def can_switch():
    # going back to normal mode is never held up
    return gate.is_ai_mode() or mcp.is_set_up()


class GateDock(QDockWidget):
    """Docked container. Native floating is not used: moving a dock between
    floating and docked can leave a see-through image on the main window."""

    def __init__(self, parent):
        super().__init__(_TITLE, parent)
        self.setObjectName('AiGateSwitcherDock')
        features = QDockWidget.DockWidgetFeature
        self.setFeatures(
            features.DockWidgetClosable | features.DockWidgetMovable)


class GatePanel(QWidget):
    """Layer list with an "allow" check box and the AI mode switch.

    The same widget is moved between the dock and a separate window.
    """

    def __init__(self, iface, on_state_changed, on_window_mode):
        super().__init__()
        self.iface = iface
        self._on_state_changed = on_state_changed
        self._filling = False
        self._collapsed = set()  # group paths the user closed
        self.switching = False  # the MCP guard waits while this is True

        body = self
        box = QVBoxLayout(body)
        self.lbl_mode = QLabel(body)
        self.lbl_mode.setWordWrap(True)
        box.addWidget(self.lbl_mode)

        self.btn_switch = QPushButton(body)
        self.btn_switch.clicked.connect(self.switch_mode)
        box.addWidget(self.btn_switch)

        row = QHBoxLayout()
        self.btn_all = QPushButton(tr('Allow all'), body)
        self.btn_none = QPushButton(tr('Clear all'), body)
        self.btn_all.clicked.connect(lambda: self._set_all(True))
        self.btn_none.clicked.connect(lambda: self._set_all(False))
        row.addWidget(self.btn_all)
        row.addWidget(self.btn_none)
        box.addLayout(row)

        self.tabs = QTabWidget(body)
        self.tree = self._make_tree(tr('Layers shown to AI'))
        self.tree.setRootIsDecorated(True)
        self.tree.itemExpanded.connect(
            lambda item: self._remember(item, False))
        self.tree.itemCollapsed.connect(
            lambda item: self._remember(item, True))
        self.layout_tree = self._make_tree(tr('Layouts shown to AI'))
        self.tabs.addTab(self.tree, tr('Layers'))
        self.tabs.addTab(self.layout_tree, tr('Layouts'))
        self.mcp_tree = self._make_tree(tr('Register as MCP plugin'))
        self.tabs.addTab(self.mcp_tree, 'MCP')
        self.tabs.currentChanged.connect(self.refresh)
        self.chk_window = QCheckBox(tr('Separate window'), self.tabs)
        self.chk_window.toggled.connect(on_window_mode)
        self.tabs.setCornerWidget(self.chk_window, Qt.Corner.TopRightCorner)
        box.addWidget(self.tabs)

        note = QLabel(tr('This prevents mistakes. It cannot stop code '
                         'running in QGIS from reading files on disk.'), body)
        note.setWordWrap(True)
        box.addWidget(note)
        # keep every tab and the check box visible on the tab row
        margins = box.contentsMargins()
        self.setMinimumWidth(self.tabs.tabBar().sizeHint().width()
                             + self.chk_window.sizeHint().width()
                             + margins.left() + margins.right() + 8)
        self.refresh()

    def _make_tree(self, header):
        tree = QTreeWidget(self)
        tree.setHeaderLabels([header, tr('Status')])
        tree.setRootIsDecorated(False)
        tree.itemChanged.connect(self._on_item_changed)
        return tree

    def _add_row(self, tree, name, state, key, checked, disabled):
        item = QTreeWidgetItem([name, state])
        item.setData(0, _ID_ROLE, key)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(
            0, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        item.setDisabled(disabled)
        tree.addTopLevelItem(item)

    def refresh(self, *_args):
        project = QgsProject.instance()
        ai = gate.is_ai_mode(project)
        blocked = gate.blocked_layers(project)

        self._filling = True
        # the lists are rebuilt: remember where the user was in each
        places = [(tree, self._place(tree))
                  for tree in (self.tree, self.layout_tree, self.mcp_tree)]
        self.tree.clear()
        root = project.layerTreeRoot()
        listed = set()
        self._add_nodes(root, self.tree.invisibleRootItem(), '', blocked, ai,
                        listed)
        for layer_id, layer in project.mapLayers().items():
            if layer_id not in listed:
                self._add_layer(self.tree.invisibleRootItem(), layer, blocked,
                                ai)
        self.tree.resizeColumnToContents(0)

        self.layout_tree.clear()
        for layout in project.layoutManager().layouts():
            marked = gate.is_layout_marked(layout)
            # layouts made while in AI mode only see allowed data
            state = tr('Allowed') if marked or ai else tr('Not allowed')
            self._add_row(self.layout_tree, layout.name(), state,
                          layout.name(), marked, ai)
        self.layout_tree.resizeColumnToContents(0)
        self._filling = False

        managed = gate.is_managed(project)
        if not ai:
            self.lbl_mode.setText(tr('Normal mode'))
            self.lbl_mode.setStyleSheet('')
        elif blocked:
            self.lbl_mode.setText(
                tr('AI mode: %d layers here are not allowed. Remove them.')
                % len(blocked))
            self.lbl_mode.setStyleSheet(
                'background:#c00000;color:white;padding:4px;font-weight:bold;')
        else:
            self.lbl_mode.setText(tr('AI mode (working copy)'))
            self.lbl_mode.setStyleSheet(
                'background:#e07800;color:white;padding:4px;font-weight:bold;')
        self._fill_mcp()
        self._filling = True
        for tree, place in places:
            self._go_back(tree, place)
        self._filling = False
        for button in (self.btn_all, self.btn_none):
            button.setEnabled(
                not ai and self.tabs.currentWidget() is not self.mcp_tree)
        self.btn_switch.setText(tr('Switch to normal mode') if ai
                                else tr('Switch to AI mode'))
        self.btn_switch.setEnabled(can_switch())
        self.btn_switch.setToolTip('' if can_switch() else not_set_up())
        self._on_state_changed(ai, len(blocked) if ai else 0, managed)

    @staticmethod
    def _key(item):
        return item.data(0, _ID_ROLE) or item.data(0, _PATH_ROLE)

    def _place(self, tree):
        item = tree.currentItem()
        key = None if item is None else self._key(item)
        return (key, max(tree.currentColumn(), 0),
                tree.verticalScrollBar().value(),
                tree.horizontalScrollBar().value())

    def _go_back(self, tree, place):
        key, column, down, across = place
        if key is not None:
            items = QTreeWidgetItemIterator(tree)
            while items.value() is not None:
                if self._key(items.value()) == key:
                    tree.setCurrentItem(items.value(), column)
                    break
                items += 1
        # the scroll range is only known once the new rows are laid out
        tree.doItemsLayout()
        tree.verticalScrollBar().setValue(down)
        tree.horizontalScrollBar().setValue(across)

    def _add_layer(self, parent, layer, blocked, ai):
        state = blocked.get(layer.id(), tr('Allowed'))
        item = QTreeWidgetItem(parent, [layer.name(), state])
        item.setData(0, _ID_ROLE, layer.id())
        self._set_check(item, Qt.CheckState.Checked if gate.is_marked(layer)
                        else Qt.CheckState.Unchecked, ai)
        return item

    def _add_nodes(self, group, parent, path, blocked, ai, listed):
        """Mirror the layer panel. Returns (layers, checked) below group."""
        total = checked = 0
        for node in group.children():
            if QgsLayerTree.isLayer(node):
                layer = node.layer()
                if layer is None:
                    continue
                listed.add(layer.id())
                self._add_layer(parent, layer, blocked, ai)
                total += 1
                checked += gate.is_marked(layer)
                continue
            item = QTreeWidgetItem(parent, [node.name(), ''])
            sub_path = path + '/' + node.name()
            item.setData(0, _PATH_ROLE, sub_path)
            count, on = self._add_nodes(node, item, sub_path, blocked, ai,
                                        listed)
            total += count
            checked += on
            if count:
                item.setText(1, tr('Allowed %d/%d') % (on, count))
                state = (Qt.CheckState.Checked if on == count
                         else Qt.CheckState.PartiallyChecked if on
                         else Qt.CheckState.Unchecked)
                self._set_check(item, state, ai)
            item.setExpanded(sub_path not in self._collapsed)
        return total, checked

    @staticmethod
    def _set_check(item, state, locked):
        # in AI mode the marks are shown but cannot be changed; the rows stay
        # enabled so that groups can still be opened
        flags = item.flags()
        if locked:
            item.setFlags(flags & ~Qt.ItemFlag.ItemIsUserCheckable)
        else:
            item.setFlags(flags | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(0, state)

    def _remember(self, item, collapsed):
        path = item.data(0, _PATH_ROLE)
        if self._filling or path is None:
            return
        if collapsed:
            self._collapsed.add(path)
        else:
            self._collapsed.discard(path)

    @staticmethod
    def _layer_ids(item):
        """Layer ids of an item and everything below it."""
        ids = []
        stack = [item]
        while stack:
            current = stack.pop()
            if current.data(0, _ID_ROLE):
                ids.append(current.data(0, _ID_ROLE))
            stack.extend(current.child(i) for i in range(current.childCount()))
        return ids

    def _fill_mcp(self):
        # registration belongs to this computer, not to the project
        self._filling = True
        self.mcp_tree.clear()
        chosen = set(mcp.registered())
        for name in mcp.installed():
            title = qgis.utils.pluginMetadata(name, 'name')
            title = name if title in ('', '__error__') else title
            state = tr('Enabled') if mcp.is_enabled(name) else tr('Disabled')
            self._add_row(self.mcp_tree, title, state, name, name in chosen,
                          False)
        self.mcp_tree.resizeColumnToContents(0)
        self._filling = False

    def _on_item_changed(self, item, column):
        if self._filling or column != 0:
            return
        allowed = item.checkState(0) == Qt.CheckState.Checked
        key = item.data(0, _ID_ROLE)
        if item.treeWidget() is self.mcp_tree:
            mcp.set_registered(key, allowed)
            QTimer.singleShot(0, self.refresh)
            return
        if item.treeWidget() is self.layout_tree:
            layout = QgsProject.instance().layoutManager().layoutByName(key)
            if layout is None:
                return
            gate.set_layout_marked(layout, allowed)
        else:
            # a group marks the layers it holds now, not ones added later
            for layer_id in self._layer_ids(item):
                layer = QgsProject.instance().mapLayer(layer_id)
                if layer is not None:
                    gate.set_marked(layer, allowed)
        QgsProject.instance().setDirty(True)
        # rebuilding here would delete the item that is still emitting the
        # signal (crashes QGIS 4), so wait until the event loop is back
        QTimer.singleShot(0, self.refresh)

    def _set_all(self, allowed):
        # the buttons act on the tab being shown
        project = QgsProject.instance()
        if self.tabs.currentWidget() is self.mcp_tree:
            return
        if self.tabs.currentWidget() is self.layout_tree:
            for layout in project.layoutManager().layouts():
                gate.set_layout_marked(layout, allowed)
        else:
            for layer in project.mapLayers().values():
                gate.set_marked(layer, allowed)
        QgsProject.instance().setDirty(True)
        self.refresh()

    def switch_mode(self):
        if not can_switch():
            return
        self.switching = True
        try:
            if gate.is_ai_mode():
                self._to_normal()
            else:
                self._to_ai()
        finally:
            self.switching = False
            self.refresh()

    def _to_ai(self):
        project = QgsProject.instance()
        errors = gate.check(project)
        if errors:
            QMessageBox.warning(self, _TITLE, '\n'.join(errors))
            return

        blocked = gate.blocked_layers(project)
        target = gate.copy_path(project.fileName())
        layouts = project.layoutManager().layouts()
        overwrite = ''
        if os.path.exists(target):
            overwrite = ' ' + tr('(will be overwritten)')
        text = [tr('%d of %d layers will be removed, '
                   'and this copy will be opened:')
                % (len(blocked), len(project.mapLayers())),
                target + overwrite,
                tr('%d of %d layouts will be removed.')
                % (len(gate.blocked_layouts(project)), len(layouts)),
                '', tr('The original project is saved as it is now first.'),
                tr('Start the MCP server yourself when you need it.')]
        if mcp.registered():
            text.append(tr('Registered MCP plugins that were disabled '
                           'will be enabled.'))
        notes = gate.leftovers(project)
        if notes:
            text += ['', tr('Stays in the copy (check it for personal data):')]
            text += ['- ' + n for n in notes]
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, _TITLE, '\n'.join(text), buttons.Ok | buttons.Cancel,
            buttons.Cancel)
        if answer != buttons.Ok:
            return

        # keep the check marks (and current work) in the original
        gate.set_managed(project)
        if not project.write():
            message = tr('Could not save the original project.')
            QMessageBox.critical(self, _TITLE,
                                 message + '\n' + project.error())
            return
        try:
            target, _removed = gate.enable(project)
        except RuntimeError as e:
            QMessageBox.critical(self, _TITLE, str(e))
            return
        # reload from disk: nothing of the removed layers stays in the project
        if not self.iface.addProject(target):
            QMessageBox.critical(
                self, _TITLE, tr('Could not open the working copy.'))
            return
        failed = mcp.enable_registered()
        if failed:
            message = tr('These plugins could not be enabled:')
            QMessageBox.warning(self, _TITLE,
                                message + '\n' + '\n'.join(failed))

    def _to_normal(self):
        project = QgsProject.instance()
        original = gate.original_path(project.fileName())
        if not original or not os.path.isfile(original):
            QMessageBox.warning(
                self, _TITLE,
                tr('The original project was not found. Open it by hand.'))
            return
        # first of all: nothing may be connected when every layer comes back
        if not mcp.block():
            QMessageBox.critical(
                self, _TITLE,
                tr('Not switching: an MCP plugin could not be stopped.'))
            return
        memory = [layer.name() for layer in project.mapLayers().values()
                  if layer.providerType() == 'memory']
        if memory:
            message = tr('Memory layers would lose their contents. '
                         'Export them to files first:')
            QMessageBox.warning(self, _TITLE,
                                message + '\n' + '\n'.join(memory))
            return
        chosen = self._choose_layouts(project)
        if chosen is None:
            return
        try:
            exported = [(name, gate.export_layout(
                project.layoutManager().layoutByName(name)))
                for name in chosen]
        except RuntimeError as e:
            QMessageBox.critical(self, _TITLE, str(e))
            return
        if not project.write():
            message = tr('Could not save the AI mode project.')
            QMessageBox.critical(self, _TITLE,
                                 message + '\n' + project.error())
            return
        if not self.iface.addProject(original):
            QMessageBox.critical(
                self, _TITLE, tr('Could not open the original project.'))
            return

        project = QgsProject.instance()
        failed = []
        for name, xml in exported:
            try:
                gate.import_layout(project, name, xml)
            except RuntimeError as e:
                failed.append(str(e))
        gate.set_managed(project)
        if not project.write():
            failed.append(tr('Could not save the original project.')
                          + ' ' + project.error())
        if failed:
            QMessageBox.warning(self, _TITLE, '\n'.join(failed))

    def _choose_layouts(self, project):
        """Ask which AI mode layouts to take back. None means cancelled."""
        names = [x.name() for x in project.layoutManager().layouts()
                 if isinstance(x, QgsPrintLayout)]
        if not names:
            return []
        dialog = QDialog(self)
        dialog.setWindowTitle(_TITLE)
        box = QVBoxLayout(dialog)
        label = QLabel(tr('Layouts to bring into the original project. '
                          'Nothing is overwritten: an existing name gets '
                          '"(AI)".'), dialog)
        label.setWordWrap(True)
        box.addWidget(label)
        view = QListWidget(dialog)
        copied = set(gate.copied_layouts(project))
        for name in names:
            item = QListWidgetItem(name, view)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            # new ones are checked, ones that already exist are not
            item.setCheckState(Qt.CheckState.Unchecked if name in copied
                               else Qt.CheckState.Checked)
        box.addWidget(view)
        standard = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(standard.Ok | standard.Cancel, dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        box.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return [view.item(i).text() for i in range(view.count())
                if view.item(i).checkState() == Qt.CheckState.Checked]
