# -*- coding: utf-8 -*-
"""English is the source language; a translation is loaded to match QGIS."""
import os

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QCoreApplication, QTranslator

_CONTEXT = 'AiGateSwitcher'


def tr(text):
    return QCoreApplication.translate(_CONTEXT, text)


def install():
    """Load the translation for the language of QGIS. Returns it, or None."""
    locale = (QgsApplication.locale() or 'en')[:2]
    path = os.path.join(os.path.dirname(__file__), 'i18n',
                        'ai_gate_switcher_%s.qm' % locale)
    if not os.path.isfile(path):
        return None
    translator = QTranslator()
    if not translator.load(path):
        return None
    QCoreApplication.installTranslator(translator)
    return translator


def remove(translator):
    if translator is not None:
        QCoreApplication.removeTranslator(translator)
