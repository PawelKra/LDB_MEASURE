"""User-interface language.

Translations live in ``i18n/ldb_<lang>.ts`` - the Qt Linguist XML that
``pylupdate6`` writes. They are read straight from that file at start-up by
:class:`TsTranslator`, so no ``lrelease`` / ``.qm`` build step is needed.
Qt's own strings (standard buttons, file dialogs) come from the
``qtbase_<lang>.qm`` that ships with PyQt6.

Refresh the catalogue after changing any user-visible string::

    pylupdate6 --no-obsolete *.py ui_*.ui -ts i18n/ldb_pl.ts

The language is picked once, before any window is built; a change made in
Settings applies on the next start.
"""
import os
import xml.etree.ElementTree as ET

from PyQt6.QtCore import QLibraryInfo, QLocale, QTranslator

from respath import resource_path

AUTO = 'auto'
DEFAULT_LANG = 'en'                 # the language the sources are written in
# (code, label) in Settings order; labels are each language's own name
LANGUAGES = [('en', 'English'), ('pl', 'Polski')]
SUPPORTED = [code for code, _ in LANGUAGES]


def catalogue_path(lang):
    return resource_path('i18n/ldb_%s.ts' % lang)


def system_language():
    """First supported language in the OS UI-language preference list,
    else :data:`DEFAULT_LANG`."""
    for name in QLocale.system().uiLanguages():
        code = name.replace('_', '-').split('-')[0].lower()
        if code in SUPPORTED:
            return code
    return DEFAULT_LANG


def resolve(lang):
    """Turn a Settings value (``auto`` / a code / junk) into a supported
    language code."""
    if lang in SUPPORTED:
        return lang
    return system_language()


class TsTranslator(QTranslator):
    """QTranslator fed from a Qt Linguist ``.ts`` file.

    Unfinished and obsolete entries are skipped, so an untranslated string
    falls back to the English source.
    """

    def __init__(self, ts_file, parent=None):
        super().__init__(parent)
        self._table = {}
        root = ET.parse(ts_file).getroot()
        for ctx in root.iter('context'):
            name = ctx.findtext('name')
            for msg in ctx.iter('message'):
                tr = msg.find('translation')
                if tr is None or tr.get('type') in ('unfinished', 'obsolete',
                                                    'vanished'):
                    continue
                if tr.text:
                    self._table[(name, msg.findtext('source'))] = tr.text

    def translate(self, context, source, disambiguation=None, n=-1):
        # None -> null QString = "no translation", so Qt falls back to the
        # source text; an empty str would be taken as a real (blank) one
        return self._table.get((context, source))

    def isEmpty(self):
        return not self._table


def install(app, lang=AUTO):
    """Install translators for ``lang`` on ``app``; return the code used.

    English needs no translator. A missing catalogue leaves the UI in
    English rather than failing the start-up.
    """
    code = resolve(lang)
    if code == DEFAULT_LANG:
        return code

    translators = []
    ts = catalogue_path(code)
    if os.path.isfile(ts):
        translators.append(TsTranslator(ts, app))

    qt = QTranslator(app)
    if qt.load('qtbase_' + code,
               QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        translators.append(qt)

    for t in translators:
        app.installTranslator(t)
    return code
