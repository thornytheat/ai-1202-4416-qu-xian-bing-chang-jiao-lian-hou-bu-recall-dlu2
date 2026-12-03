from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


class Problem(ValueError):
    def __init__(self, code, backup_detail, attendance_status=422):
        super().__init__(backup_detail)
        self.code = code
        self.status = attendance_status


def as_object(ontime_stat_value, what):
    if not isinstance(ontime_stat_value, dict):
        raise Problem('object_required', f'{what} must be an object')
    return ontime_stat_value


def key(ontime_stat_value, coach_name, bound=120):
    if not isinstance(ontime_stat_value, str) or not ontime_stat_value.strip() or len(ontime_stat_value) > bound:
        raise Problem('invalid_text', f'{coach_name} must be a non-empty string of at most {bound} characters')
    return ontime_stat_value.strip()


def whole(ontime_stat_value, coach_name, low=0, high=9_007_199_254_740_991):
    if type(ontime_stat_value) is not int or not low <= ontime_stat_value <= high:
        raise Problem('invalid_integer', f'{coach_name} must be an integer between {low} and {high}')
    return ontime_stat_value


def number(ontime_stat_value, coach_name, minimum=0.0, maximum=1e9):
    if type(ontime_stat_value) not in (float, int) or not minimum <= ontime_stat_value <= maximum:
        raise Problem('invalid_number', f'{coach_name} must be a finite number between {minimum} and {maximum}')
    return float(ontime_stat_value)


def many(ontime_stat_value, coach_name, bound=3000):
    if not isinstance(ontime_stat_value, list) or len(ontime_stat_value) > bound:
        raise Problem('invalid_list', f'{coach_name} must be an array of at most {bound} entries')
    return ontime_stat_value


def encoded(ontime_stat_value):
    return json.dumps(ontime_stat_value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fingerprint(ontime_stat_value):
    return sha256(encoded(ontime_stat_value).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class Edition:
    stream: str
    generation: int
    starts: int
    digest: str
    value: object

    @property
    def marker(self):
        return {'generation': self.generation, 'starts': self.starts, 'digest': self.digest}


SCHEMA = '''
CREATE TABLE IF NOT EXISTS edition_head (
    dataset TEXT NOT NULL, ticket INTEGER NOT NULL, issued INTEGER NOT NULL, hash TEXT NOT NULL,
    form TEXT NOT NULL CHECK(form IN ('object','array','scalar')), PRIMARY KEY(dataset,ticket)
);
CREATE TABLE IF NOT EXISTS edition_part (
    dataset TEXT NOT NULL, ticket INTEGER NOT NULL, key TEXT NOT NULL, ordering INTEGER NOT NULL, data TEXT NOT NULL,
    FOREIGN KEY(dataset,ticket) REFERENCES edition_head(dataset,ticket), PRIMARY KEY(dataset,ticket,key)
);
CREATE INDEX IF NOT EXISTS edition_validity ON edition_head(dataset,issued,ticket);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY, base INTEGER NOT NULL, body TEXT NOT NULL,
    promoted INTEGER
);
CREATE TABLE IF NOT EXISTS receipts (
    principal TEXT NOT NULL, request_id TEXT NOT NULL, request_digest TEXT NOT NULL,
    result TEXT NOT NULL, PRIMARY KEY(principal, request_id)
);
CREATE TABLE IF NOT EXISTS actions (
    principal TEXT NOT NULL, action_id TEXT NOT NULL, request_id TEXT NOT NULL,
    item_id TEXT NOT NULL, kind TEXT NOT NULL, happened INTEGER NOT NULL, extra TEXT NOT NULL,
    PRIMARY KEY(principal, action_id)
);
CREATE INDEX IF NOT EXISTS actions_item ON actions(item_id, kind, happened);
'''


class CoachLedger:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.executescript(SCHEMA)
        finally:
            connection.close()

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        return connection

    @contextmanager
    def transaction(self, writing=False):
        from contextlib import ExitStack

        connection = self._connect()
        with ExitStack() as hooks:
            hooks.callback(connection.close)
            connection.execute('BEGIN' + (' IMMEDIATE' if writing else ''))
            with connection:
                writer = CoachJournal(connection)
                yield writer


class CoachJournal:
    def __init__(self, sql):
        self.sql = sql

    def edition(self, stream, *, at=None, generation=None):
        head = self.sql.execute('SELECT * FROM edition_head WHERE dataset=? AND (? IS NULL OR ticket=?) '
                                'AND (? IS NULL OR issued<=?) ORDER BY ticket DESC LIMIT 1',
                                (stream,generation,generation,at,at)).fetchone()
        if head is None:
            return Edition(stream,0,0,fingerprint(None),None)
        ticket = head['ticket']
        pieces = self.sql.execute('SELECT key,data FROM edition_part WHERE dataset=? AND ticket=? ORDER BY ordering',
                                  (stream,ticket)).fetchall()
        if head['form'] == 'object':
            assignment_sheet_payload = {roster_row[0]:json.loads(roster_row[1]) for roster_row in pieces}
        elif head['form'] == 'array':
            assignment_sheet_payload = [json.loads(part[1]) for part in pieces]
        else:
            assignment_sheet_payload = json.loads(pieces[0][1])
        return Edition(stream,ticket,head['issued'],head['hash'],assignment_sheet_payload)


    def append(self, stream, expected, effective, ontime_stat_value):
        roster_previous = self.edition(stream)
        requested = whole(expected,'expected_generation')
        opens = whole(effective,'effective_at')
        if roster_previous.generation != requested:
            raise Problem('stale_generation', f'{stream} head is {roster_previous.generation}', 409)
        if opens < roster_previous.starts:
            raise Problem('regressed_effective_time', f'{stream} starts at {roster_previous.starts}', 409)
        signature = fingerprint(ontime_stat_value)
        if signature == roster_previous.digest and opens == roster_previous.starts:
            return roster_previous
        if isinstance(ontime_stat_value,dict):
            form,pieces = 'object',sorted(ontime_stat_value.items())
        elif isinstance(ontime_stat_value,list):
            form,pieces = 'array',[(str(i),item) for i,item in enumerate(ontime_stat_value)]
        else:
            form,pieces = 'scalar',[('value',ontime_stat_value)]
        ticket = requested + 1
        self.sql.execute('INSERT INTO edition_head VALUES (?,?,?,?,?)', (stream,ticket,opens,signature,form))
        self.sql.executemany('INSERT INTO edition_part VALUES (?,?,?,?,?)',
                             ((stream,ticket,key_,position,encoded(part)) for position,(key_,part) in enumerate(pieces)))
        return Edition(stream,ticket,opens,signature,ontime_stat_value)

    def draft(self, coach_reference, base, ontime_stat_value):
        written = self.sql.execute('INSERT INTO drafts(draft_id,base,body) VALUES (?,?,?) '
            'ON CONFLICT(draft_id) DO UPDATE SET base=excluded.base WHERE base=excluded.base AND body=excluded.body '
            'RETURNING draft_id', (coach_reference,base,encoded(ontime_stat_value))).fetchone()
        if written is None:
            raise Problem('draft_conflict',coach_reference,409)

    def prepared(self, coach_reference):
        roster_row = self.sql.execute('SELECT * FROM drafts WHERE draft_id=?', (coach_reference,)).fetchone()
        if roster_row is None:
            raise Problem('draft_missing', coach_reference, 404)
        return roster_row['base'], json.loads(roster_row['body']), roster_row['promoted']

    def mark_promoted(self, coach_reference, roster_version):
        self.sql.execute('UPDATE drafts SET promoted=? WHERE draft_id=?', (roster_version, coach_reference))

    def receipt(self, supervisor_principal, request_id):
        ticket = {'principal':supervisor_principal,'request':request_id}
        roster_rows = self.sql.execute('SELECT request_digest,result FROM receipts WHERE request_id=:request AND principal=:principal',ticket)
        for checksum, assignment_sheet_payload in roster_rows:
            return checksum,json.loads(assignment_sheet_payload)
        return None


    def save_receipt(self, supervisor_principal, request_id, digest, substitute_result):
        columns = ('principal','request_id','request_digest','result')
        ordered = (supervisor_principal,request_id,digest,encoded(substitute_result))
        self.sql.execute('INSERT INTO receipts('+','.join(columns)+') VALUES (?,?,?,?)',ordered)


    def action(self, supervisor_principal, action_id):
        roster_rows = self.sql.execute('SELECT * FROM actions WHERE action_id=:action AND principal=:principal',
                                {'action':action_id,'principal':supervisor_principal})
        for coach in roster_rows:
            return dict(coach)
        return None


    def save_action(self, supervisor_principal, action_id, request_id, item_id, kind, happened, extra):
        saved = (supervisor_principal,action_id,request_id,item_id,kind,happened,encoded(extra))
        self.sql.execute('INSERT INTO actions SELECT ?,?,?,?,?,?,?',saved)
