import hashlib
import json
import re
from datetime import date, datetime
from uuid import uuid4

from harness.core.utils import now_ms


CATEGORIES = {
    'facts': 'Facts', 'preferences': 'Preferences', 'projects': 'Projects', 'decisions': 'Decisions',
    'commitments': 'Commitments', 'openTasks': 'Open tasks', 'people': 'People', 'uncertainties': 'Uncertainties',
}
BASES = {'explicit_user_statement', 'observed_result', 'inference'}
SERVICES = {'ChatGPT', 'Claude', 'Other'}
MAX_PAYLOAD = 24000
MAX_ITEMS = 30
MAX_TEXT = 1000
SECRET = re.compile(
    r'\b(?:sk-[\w-]{20,}|gh[pousr]_[\w]{20,}|xox[baprs]-[\w-]{12,}|AIza[\w-]{30,}|AKIA[A-Z0-9]{16}|ya29\.[\w-]{16,})'
    r'|-----BEGIN (?:\w+ )?PRIVATE KEY-----'
    r'|\bBearer\s+[\w.-]{16,}|\beyJ[\w-]{8,}\.[\w-]{10,}\.[\w-]{8,}'
    r'|\b(?:password|passphrase|api[ _-]?key|access[ _-]?token|refresh[ _-]?token|client[ _-]?secret|cookie)\s*[:=]\s*["\']?[^\s,;"}]{4,}',
    re.IGNORECASE,
)
IGNORED_WORDS = set('about after again also always and another because before being could does from have into many more most never only other should some than that their them then there these they this those through very want were what when where which while will with would your'.split())
FENCE = chr(96) * 3


def initialize_imports(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS context_imports(
            id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE, service TEXT NOT NULL, label TEXT NOT NULL,
            scope TEXT NOT NULL, generated_at TEXT, created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS context_import_items(
            id TEXT PRIMARY KEY, import_id TEXT NOT NULL, category TEXT NOT NULL, position INTEGER NOT NULL,
            original TEXT NOT NULL, text_digest TEXT NOT NULL, document_id TEXT, memory_id TEXT,
            outcome TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_import_items_batch ON context_import_items(import_id, position);
        CREATE INDEX IF NOT EXISTS idx_import_items_document ON context_import_items(document_id);
        CREATE INDEX IF NOT EXISTS idx_import_items_digest ON context_import_items(text_digest);
    """)


def _digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _normalize_claim(value):
    return ' '.join(value.casefold().split())


def _checked_text(value, label, limit, *, optional=False):
    if optional and value is None:
        return None
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any((ord(char) < 32 and char not in '\n\r\t') or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise ValueError(f'{label} must have 1–{limit} text characters')
    if SECRET.search(value):
        raise ValueError('Remove passwords, tokens, cookies, and other credentials before importing')
    return value.strip()


def _date(value, label, *, timestamp=False):
    value = _checked_text(value, label, 40 if timestamp else 10, optional=True)
    if value is not None:
        try:
            if timestamp:
                datetime.fromisoformat(value)
            else:
                date.fromisoformat(value)
        except ValueError:
            raise ValueError(f'{label} must use ISO dates or be null') from None
    return value


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('JSON fields must be unique')
    return result


def _parse_json(payload, service):
    try:
        data = json.loads(payload, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError):
        raise ValueError('Return a valid version 1 handoff JSON object with unique fields') from None
    headers = {'formatVersion', 'sourceService', 'scope', 'generatedAt'}
    if (not isinstance(data, dict) or not {'formatVersion', 'sourceService', 'scope'} <= data.keys()
            or not data.keys() <= headers | CATEGORIES.keys()
            or type(data['formatVersion']) is not int or data['formatVersion'] != 1):
        raise ValueError('Use version 1 with scope, sourceService, and the supported item sections')
    declared = _checked_text(data['sourceService'], 'Source service', 32)
    if declared.casefold() != service.casefold():
        raise ValueError('Select the provider named in the pasted handoff')
    scope = _checked_text(data['scope'], 'Source scope', 1200)
    generated_at = _date(data.get('generatedAt'), 'Generated date', timestamp=True)
    items = []
    for category in CATEGORIES:
        section = data.get(category, [])
        if not isinstance(section, list) or len(section) > MAX_ITEMS:
            raise ValueError('Handoff sections must be bounded arrays')
        for raw in section:
            if (not isinstance(raw, dict) or 'text' not in raw or 'basis' not in raw
                    or not raw.keys() <= {'text', 'basis', 'sourceReference', 'date', 'status'}):
                raise ValueError('Each JSON item needs text and basis; other supported fields are sourceReference, date, and status')
            basis = raw['basis']
            if not isinstance(basis, str) or basis not in BASES:
                raise ValueError('Each item must distinguish an explicit user statement, observed result, or inference')
            items.append(dict(
                category=category, text=_checked_text(raw['text'], 'Item', MAX_TEXT), basis=basis,
                sourceReference=_checked_text(raw.get('sourceReference'), 'External reference', 240, optional=True),
                date=_date(raw.get('date'), 'Item date'),
                status=_checked_text(raw.get('status'), 'Item status', 80, optional=True),
            ))
    return scope, generated_at, items


def _parse_markdown(payload):
    section = None
    sections = {label.casefold(): key for key, label in CATEGORIES.items()} | {'scope': 'scope'}
    scope = []
    items = []
    for line in payload.splitlines():
        line = line.strip()
        if not line:
            continue
        heading = re.fullmatch(r'#{1,6}\s+(.+?)\s*#*', line)
        if heading:
            name = heading[1].casefold()
            if name in ('handoff', 'context handoff') and section is None:
                continue
            section = sections.get(name)
            if not section:
                raise ValueError('Use Scope and the labeled handoff sections in Markdown')
        elif section == 'scope':
            scope.append(line.removeprefix('- ').removeprefix('* '))
        elif section and (bullet := re.fullmatch(r'(?:[-*+]|\d+[.)])\s+(.+)', line)):
            text, *metadata = re.split(r'\s+\|\s+(?=(?:basis|source|date|status):)', bullet[1])
            fields = {}
            for field in metadata:
                key, _, value = field.partition(':')
                if key in fields:
                    raise ValueError('Markdown item fields must be unique')
                fields[key] = value.strip()
            basis = fields.get('basis', 'inference')
            if basis not in BASES:
                raise ValueError('Use a supported basis in Markdown, or leave it out for inference')
            items.append(dict(
                category=section, text=_checked_text(text, 'Item', MAX_TEXT), basis=basis,
                sourceReference=_checked_text(fields.get('source'), 'External reference', 240, optional=True),
                date=_date(fields.get('date'), 'Item date'),
                status=_checked_text(fields.get('status'), 'Item status', 80, optional=True),
            ))
        else:
            raise ValueError('Use one bullet per item under a labeled Markdown heading, with a Scope section')
    return _checked_text('\n'.join(scope), 'Source scope', 1200), None, items


def parse_handoff(service, label, payload):
    if not isinstance(service, str) or service not in SERVICES:
        raise ValueError('Select ChatGPT, Claude, or Other')
    label = _checked_text(label, 'Source label', 120, optional=True) if label != '' else None
    payload = _checked_text(payload, 'Handoff', MAX_PAYLOAD)
    if len(payload.encode('utf-8')) > MAX_PAYLOAD:
        raise ValueError('Handoff exceeds the 24,000-byte import limit')
    if payload.startswith(FENCE):
        lines = payload.splitlines()
        if len(lines) < 3 or lines[0].casefold() not in (FENCE, FENCE+'json', FENCE+'markdown', FENCE+'md') or lines[-1] != FENCE:
            raise ValueError('Paste one complete JSON object or a complete Markdown handoff')
        payload = '\n'.join(lines[1:-1]).strip()
    scope, generated_at, items = _parse_json(payload, service) if payload.startswith(('{', '[')) else _parse_markdown(payload)
    if not 1 <= len(items) <= MAX_ITEMS:
        raise ValueError('A handoff must contain between 1 and 30 items')
    normalized = dict(service=service, label=label or '', scope=scope, generatedAt=generated_at, items=items)
    encoded = json.dumps({**normalized, 'label': normalized['label'].casefold()}, ensure_ascii=False, sort_keys=True)
    return normalized | {'fingerprint': _digest(encoded)}


def _words(text):
    return {word for word in re.findall(r'[\w-]{3,}', text.casefold()) if word not in IGNORED_WORDS}


def _related(left, right):
    shared = len(left & right)
    return shared >= 2 and shared * 2 >= min(len(left), len(right))


def forget_import_items(store, *, document_ids=(), source_ids=(), phrases=()):
    ids = {value.partition(':')[2] for value in source_ids if value.startswith('import:')}
    memory_ids = {value.partition(':')[2] for value in source_ids if value.startswith('memory:')}
    document_ids = set(document_ids)
    phrases = {phrase for phrase in phrases if phrase}
    if not (ids or document_ids or memory_ids or phrases):
        return set()
    if phrases:
        rows = store.db.execute('SELECT id,import_id,document_id,memory_id,original,text_digest FROM context_import_items').fetchall()
    else:
        rows = store.db.execute('''SELECT id,import_id,document_id,memory_id,original,text_digest FROM context_import_items
            WHERE id IN (SELECT value FROM json_each(?)) OR document_id IN (SELECT value FROM json_each(?))
            OR memory_id IN (SELECT value FROM json_each(?))''',
            (json.dumps(sorted(ids)), json.dumps(sorted(document_ids)), json.dumps(sorted(memory_ids)))).fetchall()
    removed = set()
    affected_batches = set()
    scrubbed = set(phrases)
    phrase_digests = {_digest(_normalize_claim(phrase)) for phrase in phrases}
    for row in rows:
        original = json.loads(row['original'])
        if (row['id'] in ids or row['document_id'] in document_ids or row['memory_id'] in memory_ids
                or row['text_digest'] in phrase_digests
                or any(phrase in value for phrase in phrases for value in original.values() if isinstance(value, str))):
            reference = f"import:{row['id']}"
            removed.add(reference)
            affected_batches.add(row['import_id'])
            scrubbed.add(original['text'])
            store.db.execute('DELETE FROM context_import_items WHERE id=?', (row['id'],))
            store.db.execute('INSERT OR IGNORE INTO retired_document_sources VALUES (?)', (reference,))
            store.db.execute('DELETE FROM memory_document_correction_terms WHERE source_ref=?', (reference,))
    if affected_batches:
        store.db.execute("UPDATE context_imports SET label='',scope='' WHERE id IN (SELECT value FROM json_each(?))",
                         (json.dumps(sorted(affected_batches)),))
    for phrase in scrubbed:
        store.db.execute('''UPDATE context_imports SET label=replace(label,?,'[forgotten]'),scope=replace(scope,?,'[forgotten]')
            WHERE instr(label,?)>0 OR instr(scope,?)>0''', (phrase, phrase, phrase, phrase))
    return removed


class ContextImports:
    def __init__(self, store, documents, workspace):
        self.store, self.documents, self.workspace = store, documents, workspace

    def _batch(self, fingerprint):
        return self.store.db.execute('SELECT * FROM context_imports WHERE fingerprint=?', (fingerprint,)).fetchone()

    def _known_claims(self):
        rows = self.store.db.execute("""SELECT id,text,'memory' AS kind,0 AS revision FROM memories WHERE provenance='explicit'
            UNION ALL SELECT id,content,'document',revision FROM memory_documents WHERE provenance='user_reviewed'""")
        return [(dict(row), _normalize_claim(row['text']), _words(row['text'])) for row in rows]

    def _comparison(self, text, known):
        normalized = _normalize_claim(text)
        for row, candidate, _ in known:
            if normalized == candidate:
                return 'duplicate', row
        existing = self.store.db.execute("""SELECT DISTINCT d.id,'document' AS kind,d.revision,d.content FROM context_import_items i
            JOIN memory_documents d ON d.id=i.document_id WHERE i.text_digest=? AND d.provenance='imported'
            ORDER BY i.rowid""", (_digest(normalized),))
        for row in existing:
            _, separator, claim = row['content'].partition('\n\n')
            if separator and _normalize_claim(claim) == normalized:
                return 'duplicate', dict(row)
        corrections = self.documents.corrections_for_query(text, 1)
        if corrections:
            row = self.documents.read(corrections[0]['source_id'])
            return 'conflict', dict(id=row['id'], kind='document', revision=row['revision'], content=row['content'])
        words = _words(text)
        for row, _, candidate_words in known:
            if _related(words, candidate_words):
                return 'conflict', row
        return 'new', None

    def preview(self, body):
        if set(body) != {'service', 'label', 'payload'}:
            raise ValueError('Supply a provider, source label, and pasted handoff')
        parsed = parse_handoff(body['service'], body['label'], body['payload'])
        batch = self._batch(parsed['fingerprint'])
        known = self._known_claims()
        seen = set()
        items = []
        for position, item in enumerate(parsed['items']):
            outcome, match = self._comparison(item['text'], known)
            normalized = _normalize_claim(item['text'])
            if outcome == 'new' and normalized in seen:
                outcome = 'duplicate'
            seen.add(normalized)
            retained_excerpt = (match.get('text') or match.get('content') or '')[:300] if match else ''
            items.append(item | {'id': position, 'outcome': outcome, 'retainedExcerpt': retained_excerpt})
        return {**parsed, 'items': items, 'previousImportId': batch['id'] if batch else None, 'privacyRevision': self.store.revision()}

    def receipt(self, row, *, repeated=False):
        items = self.store.db.execute("""SELECT i.id,i.category,i.outcome,d.id AS documentId,m.id AS memoryId,d.path AS path
            FROM context_import_items i LEFT JOIN memory_documents d ON d.id=i.document_id
            LEFT JOIN memories m ON m.id=i.memory_id WHERE i.import_id=? ORDER BY i.position""", (row['id'],))
        return dict(id=row['id'], service=row['service'], label=row['label'], scope=row['scope'],
                    createdAt=row['created_at'], repeated=repeated, items=[dict(item) for item in items])

    def source(self, identifier):
        row = self.store.db.execute("""SELECT i.*,b.service,b.label,b.scope,b.generated_at,b.created_at,
            d.id AS current_document_id,m.id AS current_memory_id
            FROM context_import_items i JOIN context_imports b ON b.id=i.import_id
            LEFT JOIN memory_documents d ON d.id=i.document_id LEFT JOIN memories m ON m.id=i.memory_id
            WHERE i.id=?""", (identifier,)).fetchone()
        if not row:
            raise ValueError('Imported source not found')
        original = json.loads(row['original'])
        values = [('External provider', row['service']), ('Source label', row['label']), ('Claimed available scope', row['scope']),
                  ('Category', CATEGORIES[row['category']]), ('Basis claimed by source', original['basis']),
                  ('External reference', original['sourceReference']), ('Item date', original['date']),
                  ('Source generated date', row['generated_at']), ('Status claimed by source', original['status']),
                  ('Original imported text', original['text'])]
        return dict(id=identifier, kind='import', title=f"{row['service']} context import", createdAt=row['created_at'],
                    content='\n\n'.join(f'{label}: {value}' for label, value in values if value),
                    documentId=row['current_document_id'], memoryId=row['current_memory_id'])

    def forget(self, identifier):
        def work():
            if not self.store.db.execute('SELECT 1 FROM context_import_items WHERE id=?', (identifier,)).fetchone():
                raise ValueError('Imported source not found')
            reference = f'import:{identifier}'
            self.documents.invalidate(source_ids=[reference], retired_sources=[reference])
            self.documents.clear_summaries()
            self.store.db.execute('UPDATE chat_turns SET context=NULL WHERE context IS NOT NULL')
            self.store.db.execute("UPDATE settings SET value=CAST(CAST(value AS INTEGER)+1 AS TEXT) WHERE key='memory_revision'")

        self.store._tx(work)

    def commit(self, body):
        if set(body) != {'service', 'label', 'payload', 'fingerprint', 'privacyRevision', 'selected'}:
            raise ValueError('Preview the handoff before confirming the selected items')
        parsed = parse_handoff(body['service'], body['label'], body['payload'])
        if body['fingerprint'] != parsed['fingerprint']:
            raise ValueError('Handoff changed; preview it again before import')
        selected = body['selected']
        if not isinstance(selected, list) or not 1 <= len(selected) <= MAX_ITEMS:
            raise ValueError('Select at least one item to import')
        edits = {}
        for edit in selected:
            if (not isinstance(edit, dict) or set(edit) != {'id', 'text'} or type(edit['id']) is not int
                    or not 0 <= edit['id'] < len(parsed['items']) or edit['id'] in edits):
                raise ValueError('The selection must reference distinct items from the current preview')
            edits[edit['id']] = _checked_text(edit['text'], 'Reviewed item', MAX_TEXT)

        def work():
            prior = self._batch(parsed['fingerprint'])
            if prior:
                return self.receipt(prior, repeated=True)
            revision = self.store.revision()
            if type(body['privacyRevision']) is not int or body['privacyRevision'] != revision:
                raise ValueError('Memory revision changed; preview the handoff again')
            identifier = str(uuid4())
            self.store.db.execute('INSERT INTO context_imports VALUES (?,?,?,?,?,?,?)',
                (identifier, parsed['fingerprint'], parsed['service'], parsed['label'], parsed['scope'], parsed['generatedAt'], now_ms()))
            known = self._known_claims()
            for position, text in sorted(edits.items()):
                item = parsed['items'][position]
                outcome, matched = self._comparison(text, known)
                source_id = str(uuid4())
                document_id = matched['id'] if outcome == 'duplicate' and matched['kind'] == 'document' else None
                memory_id = matched['id'] if outcome == 'duplicate' and matched['kind'] == 'memory' else None
                self.store.db.execute('INSERT INTO context_import_items VALUES (?,?,?,?,?,?,?,?,?)',
                    (source_id, identifier, item['category'], position, json.dumps(item, ensure_ascii=False),
                     _digest(_normalize_claim(text)), document_id, memory_id, outcome))
                if outcome == 'duplicate':
                    continue
                path = f"memory/agent/imports/{source_id}.md"
                content = (f"{CATEGORIES[item['category']]} · imported from {parsed['service']} · {item['basis'].replace('_', ' ')}\n\n"
                           + '\n'.join(f'    {line}' for line in text.splitlines()))
                self.documents.check_workspace(self.workspace, path)
                doc = self.documents.save(dict(path=path, content=content, sourceIds=[f'import:{source_id}']),
                                          imported=True, privacy_revision=revision)
                self.store.db.execute('UPDATE context_import_items SET document_id=? WHERE id=?', (doc['id'], source_id))
                if outcome == 'conflict':
                    self.documents._hold_document(doc['id'], matched['id'], matched['revision'])
            return self.receipt(self._batch(parsed['fingerprint']))

        return self.store._tx(work)
