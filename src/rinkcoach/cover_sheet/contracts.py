from dataclasses import dataclass

from ..storage import Problem, as_object, key


@dataclass(frozen=True)
class CoverSheetAction:
    action_id: str
    request_id: str
    kind: str
    item_id: str
    note: str | None

    @classmethod
    def read(cls, assignment_sheet_payload):
        roster_row = as_object(assignment_sheet_payload, 'feedback')
        description = key(roster_row['note'], 'note', 400) if roster_row.get('note') else None
        kind = key(roster_row.get('kind'), 'kind')
        item = roster_row.get('item_id')
        return cls(key(roster_row.get('action_id'), 'action_id'), key(roster_row.get('request_id'), 'request_id'),
                   kind, key(item, 'item_id') if item is not None else '', description)


@dataclass(frozen=True)
class CoverSheetBinding:
    decision_versions: dict
    live_versions: dict
    retrieval_key: str

    def outdated(self, ontime_stat_observed):
        return sorted(section for section, expected in self.live_versions.items() if ontime_stat_observed.get(section) != expected)

    def describe(self):
        return {'query_editions': self.decision_versions, 'live_editions': self.live_versions,
                'retrieval_key': self.retrieval_key}
