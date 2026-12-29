"""Sapwood: stored as the Heidelberg ``SapWoodRings`` COUNT of outer sapwood
rings, shown / entered in the UI as the number of the last heartwood ring
counted from the start of the series (Length - count)."""
import pytest

import classes


def _fh(path, header, n=130):
    meas = ' '.join(['   100'] * n)
    path.write_text('HEADER:\nKeyCode=S1\n' + header +
                    'DateEnd=%d\nLength=%d\nDATA:Tree\n%s\n' % (1800, n, meas))
    return str(path)


def _seq(n=130, **meta):
    d = {'KeyCode': 'S1', 'DateBegin': 1671, 'measurements': [100] * n}
    d.update(meta)
    return classes.Sequence(d)


def test_read_fh_sapwoodrings_gives_count_and_index(tmp_path):
    seq = classes.read_fh([_fh(tmp_path / 'a.fh', 'SapWoodRings=10\n')])['S1']
    assert seq.Length() == 130
    assert seq.SapWood() == 10
    assert seq.sapwood_index() == 120


def test_read_fh_sapwoodrings_zero_means_no_sapwood():
    seq = classes.read_fh(['dane_test/proba_a.fh'])['proba_a']
    assert seq.SapWood() == 0
    assert seq.sapwood_index() is None
    assert seq.sapwood_index_text() == ''


def test_read_fh_legacy_sapwood_key_still_loads(tmp_path):
    seq = classes.read_fh([_fh(tmp_path / 'a.fh', 'SapWood=10\n')])['S1']
    assert seq.SapWood() == 10
    assert seq.sapwood_index() == 120
    assert 'SapWood' not in seq.sample


@pytest.mark.parametrize('header', ['SapWood=3\nSapWoodRings=10\n',
                                    'SapWoodRings=10\nSapWood=3\n'])
def test_read_fh_standard_key_beats_a_legacy_one(tmp_path, header):
    seq = classes.read_fh([_fh(tmp_path / 'a.fh', header)])['S1']
    assert seq.SapWood() == 10


def test_write_fh_writes_sapwoodrings_only(tmp_path):
    seq = _seq(SapWood=10)                 # legacy key in, standard key out
    out = tmp_path / 'o.fh'
    classes.write_fh(str(out), {'S1': seq})
    lines = out.read_text().splitlines()
    assert 'SapWoodRings=10' in lines
    assert not any(ln.startswith('SapWood=') for ln in lines)


def test_fh_round_trip_is_stable(tmp_path):
    src = classes.read_fh([_fh(tmp_path / 'a.fh',
                               'SapWood=4\nSapWoodRings=10\n')])
    first = tmp_path / 'b.fh'
    classes.write_fh(str(first), src)
    again = classes.read_fh([str(first)])
    second = tmp_path / 'c.fh'
    classes.write_fh(str(second), again)
    assert first.read_text() == second.read_text()
    assert again['S1'].SapWood() == 10
    assert again['S1'].sapwood_index() == 120
    assert first.read_text().count('SapWood') == 1


def test_set_meta_any_spelling_keeps_a_single_key():
    seq = _seq()
    seq.set_meta('SapWood', 7)
    seq.set_meta('sapwoodrings', '9')
    assert [k for k in seq.sample if classes.is_sapwood_key(k)] == \
        ['SapWoodRings']
    assert seq.SapWood() == 9


@pytest.mark.parametrize('index, count', [(120, 10), (0, 130), (130, 0),
                                          ('120', 10), (' 7 ', 123),
                                          ('', 0), (None, 0)])
def test_set_sapwood_index(index, count):
    seq = _seq()
    seq.set_sapwood_index(index)
    assert seq.SapWood() == count


@pytest.mark.parametrize('bad', [131, -1, '-1', 'abc', '1.5'])
def test_set_sapwood_index_rejects_out_of_range(bad):
    seq = _seq(SapWoodRings=10)
    with pytest.raises(ValueError):
        seq.set_sapwood_index(bad)
    assert seq.SapWood() == 10                  # unchanged


def test_absurd_count_shows_index_zero():
    assert _seq(SapWoodRings=500).sapwood_index() == 0


# --- means -------------------------------------------------------------

def test_mean_of_one_sample_equals_the_sample():
    db = classes.DataBase('s')
    s1 = _seq(n=50, SapWoodRings=10)
    db.add_seq('s', {'S1': s1})
    db.add_seq('s', {'S2': classes.Sequence(
        {'KeyCode': 'S2', 'DateBegin': 1, 'measurements': [1, 2, 3]})})

    mean = db.calculate_mean('s', ['S1'])       # exactly that one sample

    assert mean.measurements() == s1.measurements()
    assert (mean.DateBegin(), mean.DateEnd(), mean.Length()) == \
        (s1.DateBegin(), s1.DateEnd(), s1.Length())
    assert mean.SapWood() == 10
    assert mean.sapwood_index() == 40
    assert mean.export_meta('Refs') == 'S1'


def test_mean_sapwood_is_averaged_as_a_count():
    db = classes.DataBase('s')
    a = classes.Sequence({'KeyCode': 'A', 'DateBegin': 1901,
                          'measurements': [100] * 20, 'SapWoodRings': 4})
    b = classes.Sequence({'KeyCode': 'B', 'DateBegin': 1901,
                          'measurements': [200] * 20, 'SapWood': 6})
    db.add_seq('s', {'A': a, 'B': b})

    mean = db.calculate_mean('s', ['A', 'B'])

    assert mean.measurements() == [150] * 20
    assert mean.SapWood() == 5
    assert 'SapWood' not in mean.sample
