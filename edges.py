"""What lies beyond the measured rings: pith, waney edge, bark and rings that
were counted but not measured. Qt-free.

The values are header fields of a .fh file under the standard Heidelberg
names, so TSAP and other programs find them:

    Pith                      present or not
    WaldKante                 waney edge: is the last ring grown there
    Bark                      present or not
    MissingRingsBefore        rings between the pith and the first measured
                              ring; dplR and fellingdater read it as the
                              pith offset
    DeltaMissingRingsBefore   uncertainty of an estimated MissingRingsBefore
    MissingRingsAfter         rings seen after the last measured one, as
                              fellingdater reads it; TSAP labels it "missing
                              rings to bark", which is the same number only
                              when the waney edge is present

MissingRingsBefore always reaches to the pith. Without the pith on the sample
it is an estimate that includes the unmeasured rings that were counted; their
own number has no standard field and is kept as UnmeasuredRingsBefore.

None of this touches the widths, the length or the dates of a series.
"""

PITH = 'Pith'
WANEY = 'WaldKante'
BARK = 'Bark'
BEFORE = 'MissingRingsBefore'
BEFORE_ERROR = 'DeltaMissingRingsBefore'
AFTER = 'MissingRingsAfter'
INNER = 'UnmeasuredRingsBefore'
KEYS = (PITH, WANEY, BARK, BEFORE, BEFORE_ERROR, AFTER, INNER)

YES, NO, UNSURE = 'yes', 'no', 'unsure'

# Written when the user chooses a state; a code read from a file stays until
# then. The codes are those of the list of TSAP header entries (F. Rinn, 2008).
# For WaldKante it has WKE (earlywood), WKL (latewood), WKX (season unknown),
# WK? (indistinct) and --- (none).
_CODES = {
    PITH: {YES: 'P', NO: '-'},
    WANEY: {YES: 'WKX', NO: '---', UNSURE: 'WK?'},
    BARK: {YES: 'B', NO: '-'},
}
_BY_LOWER = {key.lower(): key for key in KEYS}


def canonical(header):
    """The standard spelling of an edge field, any other name unchanged."""
    return _BY_LOWER.get(header.strip().lower(), header)


def _state(seq, key):
    raw = str(seq.sample.get(key, '')).strip()
    if not raw:
        return None
    if not raw.strip('-') or raw.lower() in ('0', 'n', 'no', 'absent'):
        return NO
    if '?' in raw and UNSURE in _CODES[key]:
        return UNSURE
    if key == WANEY and not raw.upper().startswith('WK'):
        return None                     # a code of another program, as +10
    return YES


def _count(seq, key):
    raw = str(seq.sample.get(key, '')).strip()
    return int(raw) if raw.isdecimal() else None


def read(seq):
    """{'pith', 'waney', 'bark': YES / NO / UNSURE / None,
    'inner', 'to_pith', 'to_pith_error', 'outer': int or None}.
    None means not recorded."""
    pith = _state(seq, PITH)
    before, inner = _count(seq, BEFORE), _count(seq, INNER)
    to_pith = error = None
    if pith == YES:
        inner = before if before is not None else inner
    elif before is not None:
        to_pith = max(0, before - (inner or 0))
        error = _count(seq, BEFORE_ERROR)
    return {'pith': pith, 'waney': _state(seq, WANEY),
            'bark': _state(seq, BARK), 'inner': inner, 'to_pith': to_pith,
            'to_pith_error': error, 'outer': _count(seq, AFTER)}


def _put(seq, key, value):
    if value is None:
        seq.sample.pop(key, None)
    else:
        seq.sample[key] = value
    seq.user_fields.add(key)


def _choose(seq, key, state):
    """Store a state under its code; the one the file had for that state is
    used again when the user comes back to it."""
    raw, old = seq.sample.get(key), _state(seq, key)
    if raw is not None:
        seq.edge_memory[key, old] = raw
    _put(seq, key, seq.edge_memory.get(
        (key, state), None if state is None else _CODES[key][state]))


def store(seq, name, value):
    """Change one of the values that read() returns. True when something
    changed."""
    old = read(seq)
    if old[name] == value:
        return False
    memory = seq.edge_memory
    if name in ('waney', 'bark'):
        _choose(seq, {'waney': WANEY, 'bark': BARK}[name], value)
    elif name == 'outer':
        _put(seq, AFTER, value)
    elif name == 'pith':
        _choose(seq, PITH, value)
        if (value == YES) != (old['pith'] == YES):
            # with the pith on the sample MissingRingsBefore is a count,
            # without it an estimate: keep the other one for a change back
            numbers = {key: seq.sample.get(key)
                       for key in (BEFORE, BEFORE_ERROR, INNER)}
            memory['numbers', old['pith'] == YES] = numbers
            back = memory.get(('numbers', value == YES))
            if back is None:
                inner = old['inner']
                back = ({BEFORE: inner, BEFORE_ERROR: None, INNER: None}
                        if value == YES else
                        {BEFORE: None, BEFORE_ERROR: None, INNER: inner})
            for key, number in back.items():
                if number != seq.sample.get(key):
                    _put(seq, key, number)
    elif old['pith'] == YES:
        if name == 'inner':
            _put(seq, BEFORE, value)
    elif name == 'inner':
        _put(seq, INNER, value)
        # an estimate that is text ("ca. 10") stays as it is
        if old['to_pith'] is not None:
            _put(seq, BEFORE, old['to_pith'] + (value or 0))
    elif name == 'to_pith':
        if value is None:
            memory[BEFORE_ERROR] = seq.sample.get(BEFORE_ERROR)
            _put(seq, BEFORE, None)
            _put(seq, BEFORE_ERROR, None)
        else:
            _put(seq, BEFORE, value + (old['inner'] or 0))
            if BEFORE_ERROR not in seq.sample:
                _put(seq, BEFORE_ERROR, memory.get(BEFORE_ERROR))
    elif old['to_pith'] is not None:
        _put(seq, BEFORE_ERROR, value)
    seq._edited = 1
    return True


def says_something(seq, key):
    """False for a field that is absent, empty or only a dash."""
    return bool(str(seq.sample.get(key, '')).strip('- '))


def own(seq, key):
    """True when the series has something of its own to say here: a value, or
    a state the user chose, "absent" included. The dashes that TSAP writes
    into every file do not count."""
    return key in seq.sample and (key in seq.user_fields
                                  or says_something(seq, key))


def recorded(seq):
    """True when the series carries edge data that only a .fh file keeps."""
    return any(own(seq, key) for key in KEYS)
