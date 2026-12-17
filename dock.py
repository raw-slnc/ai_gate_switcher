# -*- coding: utf-8 -*-
import os

import qgis.utils
from qgis.core import QgsLayerTree, QgsPrintLayout, QgsProject
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QDockWidget,
                                 QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox,
                                 QPushButton, QTabWidget, QTreeWidget, QTreeWidgetItem,
                                 QVBoxLayout, QWidget)

from . import gate, mcp

_ID_ROLE = Qt.ItemDataRole.UserRole
_PATH_ROLE = Qt.ItemDataRole.UserRole + 1
_TITLE = 'AI Gate Switcher'
NOT_SET_UP = '「MCP」タブでMCPプラグインを登録すると切り替えられます。'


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
        self.setFeatures(features.DockWidgetClosable | features.DockWidgetMovable)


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
        self.btn_all = QPushButton('すべて許可', body)
        self.btn_none = QPushButton('すべて解除', body)
        self.btn_all.clicked.connect(lambda: self._set_all(True))
        self.btn_none.clicked.connect(lambda: self._set_all(False))
        row.addWidget(self.btn_all)
        row.addWidget(self.btn_none)
        box.addLayout(row)

        self.tabs = QTabWidget(body)
        self.tree = self._make_tree('AIに通すレイヤー')
        self.tree.setRootIsDecorated(True)
        self.tree.itemExpanded.connect(lambda item: self._remember(item, False))
        self.tree.itemCollapsed.connect(lambda item: self._remember(item, True))
        self.layout_tree = self._make_tree('AIに通すレイアウト')
        self.tabs.addTab(self.tree, 'レイヤー')
        self.tabs.addTab(self.layout_tree, 'レイアウト')
        self.mcp_tree = self._make_tree('MCPプラグインとして登録')
        self.tabs.addTab(self.mcp_tree, 'MCP')
        self.tabs.currentChanged.connect(self.refresh)
        self.chk_window = QCheckBox('別ウィンドウ', self.tabs)
        self.chk_window.toggled.connect(on_window_mode)
        self.tabs.setCornerWidget(self.chk_window, Qt.Corner.TopRightCorner)
        box.addWidget(self.tabs)

        note = QLabel('操作ミスを防ぐための仕組みです。QGIS内で動くコードが'
                      'ディスク上のファイルを読むことは防げません。', body)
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
        tree.setHeaderLabels([header, '状態'])
        tree.setRootIsDecorated(False)
        tree.itemChanged.connect(self._on_item_changed)
        return tree

    def _add_row(self, tree, name, state, key, checked, disabled):
        item = QTreeWidgetItem([name, state])
        item.setData(0, _ID_ROLE, key)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(0, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        item.setDisabled(disabled)
        tree.addTopLevelItem(item)

    def refresh(self, *_args):
        project = QgsProject.instance()
        ai = gate.is_ai_mode(project)
        blocked = gate.blocked_layers(project)

        self._filling = True
        scroll = self.tree.verticalScrollBar().value()
        self.tree.clear()
        root = project.layerTreeRoot()
        listed = set()
        self._add_nodes(root, self.tree.invisibleRootItem(), '', blocked, ai, listed)
        for layer_id, layer in project.mapLayers().items():
            if layer_id not in listed:
                self._add_layer(self.tree.invisibleRootItem(), layer, blocked, ai)
        self.tree.resizeColumnToContents(0)
        self.tree.verticalScrollBar().setValue(scroll)

        self.layout_tree.clear()
        for layout in project.layoutManager().layouts():
            marked = gate.is_layout_marked(layout)
            # layouts made while in AI mode only see allowed data
            state = '通す' if marked or ai else '未許可'
            self._add_row(self.layout_tree, layout.name(), state, layout.name(),
                          marked, ai)
        self.layout_tree.resizeColumnToContents(0)
        self._filling = False

        managed = gate.is_managed(project)
        if not ai:
            self.lbl_mode.setText('通常モード')
            self.lbl_mode.setStyleSheet('')
        elif blocked:
            self.lbl_mode.setText(
                'AIモード：通さないはずのレイヤーが %d 件あります。外してください。' % len(blocked))
            self.lbl_mode.setStyleSheet(
                'background:#c00000;color:white;padding:4px;font-weight:bold;')
        else:
            self.lbl_mode.setText('AIモード（作業用の写し）')
            self.lbl_mode.setStyleSheet(
                'background:#e07800;color:white;padding:4px;font-weight:bold;')
        self._fill_mcp()
        for button in (self.btn_all, self.btn_none):
            button.setEnabled(not ai and self.tabs.currentWidget() is not self.mcp_tree)
        self.btn_switch.setText('通常モードへ切り替える' if ai else 'AIモードへ切り替える')
        self.btn_switch.setEnabled(can_switch())
        self.btn_switch.setToolTip('' if can_switch() else NOT_SET_UP)
        self._on_state_changed(ai, len(blocked) if ai else 0, managed)

    def _add_layer(self, parent, layer, blocked, ai):
        item = QTreeWidgetItem(parent, [layer.name(), blocked.get(layer.id(), '通す')])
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
            count, on = self._add_nodes(node, item, sub_path, blocked, ai, listed)
            total += count
            checked += on
            if count:
                item.setText(1, '許可 %d/%d' % (on, count))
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
            self._add_row(self.mcp_tree, title, '有効' if mcp.is_enabled(name) else '無効',
                          name, name in chosen, False)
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
        text = ['%d 件中 %d 件のレイヤーを外し、次の写しを開きます。'
                % (len(project.mapLayers()), len(blocked)),
                'レイアウト %d 件中 %d 件を外します。'
                % (len(project.layoutManager().layouts()), len(gate.blocked_layouts(project))),
                target + ('（上書きします）' if os.path.exists(target) else ''),
                '', '元のプロジェクトは、先に現在の状態で保存します。',
                'MCPサーバーは必要なときに自分で起動してください。']
        if mcp.registered():
            text.append('無効にしていた登録MCPプラグインを有効に戻します。')
        notes = gate.leftovers(project)
        if notes:
            text += ['', '写しに残るもの（個人情報がないか確認してください）:']
            text += ['・' + n for n in notes]
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(self, _TITLE, '\n'.join(text),
                                      buttons.Ok | buttons.Cancel, buttons.Cancel)
        if answer != buttons.Ok:
            return

        # keep the check marks (and current work) in the original
        gate.set_managed(project)
        if not project.write():
            QMessageBox.critical(self, _TITLE, '元のプロジェクトを保存できませんでした。\n'
                                 + project.error())
            return
        try:
            target, _removed = gate.enable(project)
        except RuntimeError as e:
            QMessageBox.critical(self, _TITLE, str(e))
            return
        # reload from disk so nothing of the removed layers stays in the project
        if not self.iface.addProject(target):
            QMessageBox.critical(self, _TITLE, '作業用の写しを開けませんでした。')
            return
        failed = mcp.enable_registered()
        if failed:
            QMessageBox.warning(self, _TITLE, '有効にできなかったプラグイン:\n'
                                + '\n'.join(failed))

    def _to_normal(self):
        project = QgsProject.instance()
        original = gate.original_path(project.fileName())
        if not original or not os.path.isfile(original):
            QMessageBox.warning(self, _TITLE, '元のプロジェクトが見つかりません。'
                                '手動で開いてください。')
            return
        # first of all: nothing may be connected when every layer comes back
        if not mcp.block():
            QMessageBox.critical(self, _TITLE, 'MCPを停止・無効化できないため、切り替えません。')
            return
        memory = [layer.name() for layer in project.mapLayers().values()
                  if layer.providerType() == 'memory']
        if memory:
            QMessageBox.warning(self, _TITLE, 'メモリレイヤーは中身が失われます。'
                                '先にファイルへ書き出してください:\n' + '\n'.join(memory))
            return
        chosen = self._choose_layouts(project)
        if chosen is None:
            return
        try:
            exported = [(name, gate.export_layout(
                project.layoutManager().layoutByName(name))) for name in chosen]
        except RuntimeError as e:
            QMessageBox.critical(self, _TITLE, str(e))
            return
        if not project.write():
            QMessageBox.critical(self, _TITLE, 'AIモードのプロジェクトを保存できませんでした。\n'
                                 + project.error())
            return
        if not self.iface.addProject(original):
            QMessageBox.critical(self, _TITLE, '元のプロジェクトを開けませんでした。')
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
            failed.append('元のプロジェクトを保存できませんでした。' + project.error())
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
        label = QLabel('元のプロジェクトへ取り込むレイアウト（上書きはせず、同じ名前には'
                       '「(AI)」を付けます）', dialog)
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
