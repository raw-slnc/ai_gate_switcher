# -*- coding: utf-8 -*-


def classFactory(iface):
    from .plugin import AiGateSwitcherPlugin
    return AiGateSwitcherPlugin(iface)
