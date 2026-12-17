# -*- coding: utf-8 -*-
"""Block the MCP plugins while a gated project is in normal mode.

Plugins registered by the user are disabled and enabled again with the same
calls the plugin manager uses. QGIS MCP is also stopped when it is not
registered. A plugin that is neither would not be noticed, so this is not a
guarantee that no AI is connected.
"""
import qgis.utils
from qgis.core import QgsSettings

# plugin package name -> it has .server (None when stopped), .action and
# .toggle_server(bool)
KNOWN = ('qgis_mcp_plugin',)

_SELF = __package__
_REGISTERED = 'ai_gate_switcher/mcp_plugins'
_DISABLED = 'ai_gate_switcher/mcp_disabled'


def _read(key):
    value = QgsSettings().value(key, [])
    if not value:
        return []
    return [value] if isinstance(value, str) else list(value)


def _write(key, names):
    QgsSettings().setValue(key, sorted(set(names)))


def installed():
    """Installed plugins that can be registered."""
    return sorted(n for n in qgis.utils.available_plugins if n != _SELF)


def registered():
    return [n for n in _read(_REGISTERED) if n != _SELF]


def set_registered(name, value):
    names = set(_read(_REGISTERED))
    if value:
        names.add(name)
    else:
        names.discard(name)
        _write(_DISABLED, [n for n in _read(_DISABLED) if n != name])
    _write(_REGISTERED, names)


def is_set_up():
    """True when an installed MCP plugin has been registered."""
    return bool(set(registered()) & set(installed()))


def is_enabled(name):
    return name in qgis.utils.plugins


def disable_registered():
    """Disable the registered plugins. Returns those that would not stop."""
    failed = []
    disabled = set(_read(_DISABLED))
    for name in registered():
        if not is_enabled(name):
            continue
        if not qgis.utils.unloadPlugin(name) or is_enabled(name):
            failed.append(name)
            continue
        # the setting the plugin manager reads: stays off after a restart
        QgsSettings().setValue('PythonPlugins/' + name, False)
        disabled.add(name)
    _write(_DISABLED, disabled)
    return failed


def enable_registered():
    """Enable what the gate disabled. Returns those that would not start."""
    failed = []
    disabled = set(_read(_DISABLED))
    for name in registered():
        if name not in disabled:
            continue
        if not is_enabled(name):
            if not (qgis.utils.loadPlugin(name)
                    and qgis.utils.startPlugin(name)):
                failed.append(name)
                continue
        QgsSettings().setValue('PythonPlugins/' + name, True)
        disabled.discard(name)
    _write(_DISABLED, disabled)
    return failed


def _known():
    return [qgis.utils.plugins[name] for name in KNOWN
            if name in qgis.utils.plugins]


def is_running():
    return any(getattr(p, 'server', None) is not None for p in _known())


def stop():
    """Stop every known MCP server. Returns True when none is left running."""
    for plugin in _known():
        if getattr(plugin, 'server', None) is None:
            continue
        plugin.toggle_server(False)
        action = getattr(plugin, 'action', None)
        if action is not None:
            action.setChecked(False)
    return not is_running()


def needs_block():
    return is_running() or any(is_enabled(n) for n in registered())


def block():
    """Stop and disable. Returns True when nothing is left that we watch."""
    stopped = stop()
    failed = disable_registered()
    return stopped and not failed
