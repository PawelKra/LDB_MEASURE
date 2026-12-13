"""UI translations: the .ts catalogue, the translator built from it, and the
widget texts the code reads back (which a translation must not change)."""
import glob
import re
import shutil
import xml.etree.ElementTree as ET

import pytest
from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QDialog, QMainWindow

import i18n


def _messages(ts_file):
    """{(context, source): (translation, type)} of a .ts file."""
    out = {}
    for ctx in ET.parse(ts_file).getroot().iter('context'):
        name = ctx.findtext('name')
        for msg in ctx.iter('message'):
            tr = msg.find('translation')
            out[(name, msg.findtext('source'))] = (tr.text, tr.get('type'))
    return out


@pytest.fixture
def polish(qapp):
    """The Polish translator installed on the running app for one test."""
    tr = i18n.TsTranslator(i18n.catalogue_path('pl'))
    qapp.installTranslator(tr)
    yield tr
    qapp.removeTranslator(tr)


def test_every_supported_language_but_english_has_a_catalogue():
    for code in i18n.SUPPORTED:
        if code != i18n.DEFAULT_LANG:
            assert _messages(i18n.catalogue_path(code))


def test_polish_catalogue_is_complete():
    unfinished = [k for k, (text, typ) in
                  _messages(i18n.catalogue_path('pl')).items()
                  if typ is not None or not text]
    assert unfinished == []


def test_catalogue_matches_the_sources(tmp_path):
    """Every translatable string in the code / .ui forms is in the
    catalogue - fails when a new string was added without re-running
    pylupdate6 (see i18n.py)."""
    from PyQt6.lupdate import lupdate

    # lupdate records each source relative to the .ts, which fails when the
    # two sit on different Windows drives (tmp on C:, checkout on D: on CI),
    # so the sources are copied next to the catalogue copy
    sources = [p for p in glob.glob('*.py') + glob.glob('dendro/*.py')
               if not p.startswith('ui_')] + glob.glob('ui_*.ui')
    for src in sources:
        dst = tmp_path / src
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dst)
    ts = tmp_path / 'i18n' / 'ldb_pl.ts'
    ts.parent.mkdir()
    shutil.copy(i18n.catalogue_path('pl'), ts)
    lupdate([str(tmp_path / s) for s in sources], [str(ts)],
            no_obsolete=True)
    assert set(_messages(ts)) == set(_messages(i18n.catalogue_path('pl')))


def test_translations_keep_the_format_placeholders():
    spec = re.compile(r'%[sd]')
    bad = [k for k, (text, _) in
           _messages(i18n.catalogue_path('pl')).items()
           if spec.findall(k[1]) != spec.findall(text or '')]
    assert bad == []


def test_translator_returns_polish_and_falls_back_to_source(polish):
    assert QCoreApplication.translate('PanelSample', 'Sample saved') \
        == 'Zapisano próbkę'
    assert QCoreApplication.translate('PanelSample', 'not in catalogue') \
        == 'not in catalogue'


def test_resolve():
    assert i18n.resolve('pl') == 'pl'
    assert i18n.resolve('en') == 'en'
    assert i18n.resolve(i18n.AUTO) in i18n.SUPPORTED
    assert i18n.resolve('xx') in i18n.SUPPORTED


def test_system_language_picks_first_supported(monkeypatch):
    class FakeLocale:
        def uiLanguages(self):
            return ['de-DE', 'pl-PL', 'en-US']
    monkeypatch.setattr(i18n.QLocale, 'system', staticmethod(FakeLocale))
    assert i18n.system_language() == 'pl'


def test_install_english_adds_no_translator(qapp):
    assert i18n.install(qapp, 'en') == 'en'
    assert QCoreApplication.translate('PanelSample', 'Sample saved') \
        == 'Sample saved'


# --- texts the code parses back out of widgets ---------------------------

def test_polish_ui_keeps_values_the_code_reads(qtbot, polish):
    from ui_LDB_Measure import Ui_MainWindow
    from ui_LDB_Settings import Ui_Dialog as Ui_Settings
    from ui_LDB_Ccoptions import Ui_DialogOpt

    main = QMainWindow()
    qtbot.addWidget(main)
    mui = Ui_MainWindow()
    mui.setupUi(main)
    # panel_sample.save_sample: extension = currentText()[1:]
    assert [mui.comboBox_format.itemText(i)
            for i in range(mui.comboBox_format.count())] \
        == ['*.fh', '*.txt', '*.avr']
    assert mui.pushButton_settings.text() == 'Ustawienia'   # it is Polish

    sett = QDialog()
    qtbot.addWidget(sett)
    sui = Ui_Settings()
    sui.setupUi(sett)
    # sett_window.write_changes: device = currentText()[:2]
    assert [sui.comboBox_device.itemText(i)[:2]
            for i in range(sui.comboBox_device.count())] == ['wo', 'pi']

    opt = QDialog()
    qtbot.addWidget(opt)
    oui = Ui_DialogOpt()
    oui.setupUi(opt)
    # ccres_window.choose_cc_job: int(label_2.text())
    assert int(oui.label_2.text()) == 5
