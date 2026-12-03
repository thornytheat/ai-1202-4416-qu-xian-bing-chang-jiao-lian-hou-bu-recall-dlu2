from dataclasses import dataclass
import unicodedata

from ..storage import Problem, key, whole


def fold(text):
    return unicodedata.normalize('NFKC', text).casefold()


@dataclass(frozen=True)
class LessonRequestsLexeme:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class LessonRequestsAlias:
    source: str
    target: str
    priority: int
    scope: str

    @classmethod
    def read(cls, assignment_sheet_form):
        if not isinstance(assignment_sheet_form, dict):
            raise Problem('invalid_alias', 'alias entries must be objects')
        source = ' '.join(fold(key(assignment_sheet_form.get('source'), 'source')).split())
        group_size_target = ' '.join(fold(key(assignment_sheet_form.get('target'), 'target')).split())
        if source == group_size_target:
            raise Problem('identity_alias', source)
        priority = whole(assignment_sheet_form.get('priority', 0), 'priority', 0, 999)
        scope = key(assignment_sheet_form.get('scope', '*'), 'scope')
        return cls(source, group_size_target, priority, scope)


@dataclass(frozen=True)
class LessonRequestsInquiry:
    text: str
    terms: tuple[str, ...]
    context_terms: tuple[str, ...]
    anchors: tuple[str, ...]
    excluded: tuple[str, ...]
    replacements: tuple[tuple[int, int, str], ...]
    edition: dict
    continuation: bool = False
