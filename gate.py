# -*- coding: utf-8 -*-
"""Layer gate logic (no GUI).

Only layers explicitly marked as allowed stay in the project while AI mode
is on. AI mode always works on a copy, so the original project file is not
rewritten.
"""
import os
import tempfile

from qgis.core import (QgsLayerTree, QgsMapLayer, QgsPrintLayout, QgsProject,
                       QgsReadWriteContext, QgsVectorLayer)
from qgis.PyQt.QtXml import QDomDocument

from .i18n import tr

SCOPE = 'ai_gate_switcher'
ALLOW_KEY = SCOPE + '/allow'
MODE_KEY = 'ai_mode'
MANAGED_KEY = 'managed'
COPIED_KEY = 'copied_layouts'
COPY_SUFFIX = '_ai'


def is_marked(layer):
    return str(layer.customProperty(ALLOW_KEY, '0')) == '1'


def set_marked(layer, allowed):
    layer.setCustomProperty(ALLOW_KEY, '1' if allowed else '0')


def is_layout_marked(layout):
    # reports have no custom properties, so they are never carried over
    getter = getattr(layout, 'customProperty', None)
    return getter is not None and str(getter(ALLOW_KEY, '0')) == '1'


def set_layout_marked(layout, allowed):
    setter = getattr(layout, 'setCustomProperty', None)
    if setter is not None:
        setter(ALLOW_KEY, '1' if allowed else '0')


def blocked_layouts(project=None):
    """Layouts (and reports) AI mode would remove."""
    project = project or QgsProject.instance()
    return [layout for layout in project.layoutManager().layouts()
            if not is_layout_marked(layout)]


def is_ai_mode(project=None):
    project = project or QgsProject.instance()
    value, _ok = project.readEntry(SCOPE, MODE_KEY, '')
    return value == '1'


def is_managed(project=None):
    """True once a project has been used with the gate."""
    project = project or QgsProject.instance()
    value, _ok = project.readEntry(SCOPE, MANAGED_KEY, '')
    return value == '1'


def set_managed(project=None):
    project = project or QgsProject.instance()
    project.writeEntry(SCOPE, MANAGED_KEY, '1')


def is_guarded(project=None):
    """A managed project holding every layer: no AI may be connected."""
    return is_managed(project) and not is_ai_mode(project)


def original_path(path):
    """Project file a copy was made from ('' if the name is not a copy)."""
    stem, ext = os.path.splitext(path)
    if not stem.endswith(COPY_SUFFIX):
        return ''
    return stem[:-len(COPY_SUFFIX)] + ext


def copied_layouts(project=None):
    """Names of the layouts that were in the copy when it was made."""
    project = project or QgsProject.instance()
    names, _ok = project.readListEntry(SCOPE, COPIED_KEY, [])
    return names


def export_layout(layout):
    """Return a print layout as template XML text."""
    handle, path = tempfile.mkstemp(suffix='.qpt')
    os.close(handle)
    try:
        if not layout.saveAsTemplate(path, QgsReadWriteContext()):
            raise RuntimeError(
                tr('Could not export the layout: %s') % layout.name())
        with open(path, encoding='utf-8') as f:
            return f.read()
    finally:
        os.remove(path)


def import_layout(project, name, xml):
    """Add an exported layout without overwriting one. Returns its name."""
    manager = project.layoutManager()
    new_name = name
    number = 1
    while manager.layoutByName(new_name) is not None:
        new_name = ('%s (AI)' % name if number == 1
                    else '%s (AI %d)' % (name, number))
        number += 1
    doc = QDomDocument()
    doc.setContent(xml)
    layout = QgsPrintLayout(project)
    _items, ok = layout.loadFromTemplate(doc, QgsReadWriteContext())
    if not ok:
        raise RuntimeError(tr('Could not load the layout: %s') % name)
    layout.setName(new_name)
    # it was made from allowed data, so it goes to the next AI copy too
    set_layout_marked(layout, True)
    manager.addLayout(layout)
    return new_name


def _depends_on(layer):
    """Ids of layers whose data this layer can expose."""
    ids = set()
    if isinstance(layer, QgsVectorLayer):
        ids.update(join.joinLayerId() for join in layer.vectorJoins())
    return ids


def blocked_layers(project=None):
    """Return {layer_id: reason} for every layer AI mode would remove."""
    project = project or QgsProject.instance()
    layers = project.mapLayers()
    blocked = {}
    for layer_id, layer in layers.items():
        if not is_marked(layer):
            blocked[layer_id] = tr('Not allowed')
        elif layer.providerType() == 'virtual':
            # a virtual layer keeps the sources of other layers in its own URI
            blocked[layer_id] = tr('Virtual layer (holds source locations)')
    # an allowed layer joined to a blocked one carries the blocked fields
    changed = True
    while changed:
        changed = False
        for layer_id, layer in layers.items():
            if layer_id not in blocked and _depends_on(layer) & set(blocked):
                blocked[layer_id] = tr('Joined to a layer that is not allowed')
                changed = True
    return blocked


def copy_path(path):
    stem, ext = os.path.splitext(path)
    return stem + COPY_SUFFIX + (ext or '.qgz')


def check(project=None):
    """Return a list of reasons why AI mode cannot be turned on."""
    project = project or QgsProject.instance()
    errors = []
    if is_ai_mode(project):
        errors.append(tr('This project is already in AI mode.'))
    if not project.fileName():
        errors.append(tr('Save the project first.'))
    elif not os.path.isfile(project.fileName()):
        errors.append(tr('Only projects saved as a file are supported.'))
    for layer in project.mapLayers().values():
        if layer.type() == QgsMapLayer.LayerType.VectorLayer \
                and layer.isEditable() and layer.isModified():
            errors.append(tr('There are unsaved edits: %s') % layer.name())
        if layer.providerType() == 'memory':
            # the copy is reloaded from disk, which empties memory layers
            errors.append(tr('A memory layer would lose its contents. '
                             'Export it to a file first: %s') % layer.name())
    return errors


def leftovers(project=None):
    """Things that stay in the copy and may still contain personal data."""
    project = project or QgsProject.instance()
    notes = []
    layouts = project.layoutManager().layouts()
    kept = len(layouts) - len(blocked_layouts(project))
    if kept:
        notes.append(tr('Allowed layouts: %d '
                        '(their text and pictures stay as they are)') % kept)
    themes = project.mapThemeCollection().mapThemes()
    if themes:
        notes.append(tr('Map themes: %d') % len(themes))
    variables = project.customVariables()
    if variables:
        notes.append(tr('Project variables: %d') % len(variables))
    if project.bookmarkManager().bookmarks():
        notes.append(tr('Bookmarks'))
    return notes


def _remove_empty_groups(group):
    """Drop groups left without layers: their names may tell something."""
    for node in list(group.children()):
        if QgsLayerTree.isGroup(node):
            _remove_empty_groups(node)
            if not node.children():
                group.removeChildNode(node)


def enable(project=None):
    """Switch to AI mode: move to a copy, then remove blocked layers.

    Returns (copy_file_path, removed_count). Raises RuntimeError on failure.
    """
    project = project or QgsProject.instance()
    errors = check(project)
    if errors:
        raise RuntimeError('\n'.join(errors))
    original = project.fileName()
    target = copy_path(original)
    blocked = list(blocked_layers(project))

    # Point the project at the copy first, so that no later save can
    # overwrite the original with layers missing.
    project.setFileName(target)
    project.writeEntry(SCOPE, MODE_KEY, '1')
    project.removeMapLayers(blocked)
    _remove_empty_groups(project.layerTreeRoot())
    manager = project.layoutManager()
    for layout in blocked_layouts(project):
        manager.removeLayout(layout)
    project.writeEntry(SCOPE, COPIED_KEY,
                       [x.name() for x in manager.layouts()])
    if not project.write():
        raise RuntimeError(
            tr('Could not save the working copy. '
               'Open the original project again.')
            + '\n' + project.error())
    return target, len(blocked)
