from ..read_catalog import SnapshotReaders
from ..storage import Problem, key, whole
from .changes import consolidate, restore_heads, visible_entries


class SubstitutePoolCatalog:
    def __init__(self):
        self.snapshots = SnapshotReaders(visible_entries)

    def stage(self, roster_transaction, assignment_sheet_form):
        coach_candidate = dict(draft=key(assignment_sheet_form.get('draft'),'draft'),
                         base=whole(assignment_sheet_form.get('expected_generation'),'expected_generation'))
        revision = coach_candidate['base']
        roster_version = roster_transaction.edition('catalog',generation=revision)
        if revision > 0 and roster_version.generation == 0:
            raise Problem('unknown_generation',str(revision),404)
        attendance_current = roster_transaction.edition('catalog')
        if revision != attendance_current.generation:
            try:
                roster_transaction.prepared(coach_candidate['draft'])
            except Problem as failure:
                if failure.code == 'draft_missing':
                    raise Problem('stale_generation',f'catalog head is {attendance_current.generation}',409) from None
                raise
        new_value, failures, applied = consolidate(assignment_sheet_form.get('changes'),roster_version.value or {})
        roster_transaction.draft(coach_candidate['draft'],revision,dict(snapshot=new_value,refused=failures,updates=applied))
        return coach_candidate | {'updated':applied,'rejected':failures}

    def publish(self, roster_transaction, assignment_sheet_form):
        coach_candidate = key(assignment_sheet_form.get('draft'),'draft')
        effective = whole(assignment_sheet_form.get('effective_at'),'effective_at')
        checkpoint = roster_transaction.prepared(coach_candidate)
        if checkpoint[2] is not None:
            attendance_current = roster_transaction.edition('catalog',generation=checkpoint[2])
            if attendance_current.starts == effective:
                return {'draft':coach_candidate,'edition':attendance_current.marker}
            raise Problem('publication_conflict',coach_candidate,409)
        roster_data = checkpoint[1]
        if not roster_data.get('updates'):
            raise Problem('no_catalog_changes','the catalog has no acceptable entries in this update',409)
        applied = roster_transaction.append('catalog',checkpoint[0],effective,roster_data['snapshot'])
        roster_transaction.mark_promoted(coach_candidate,applied.generation)
        return {'draft':coach_candidate, 'edition': applied.marker}

    def restore(self, roster_transaction, assignment_sheet_form):
        desired = whole(assignment_sheet_form.get('target_generation'), 'target_generation', 1)
        baseline = roster_transaction.edition('catalog', generation=desired)
        if baseline.generation == 0:
            raise Problem('unknown_generation', str(desired), 404)
        latest = roster_transaction.edition('catalog')
        head = restore_heads(baseline.value, latest.value)
        roster_edition = roster_transaction.append('catalog', assignment_sheet_form.get('expected_generation'), assignment_sheet_form.get('effective_at'), head)
        return {'restored_from': desired, 'edition': roster_edition.marker}

    def at(self, roster_transaction, at):
        roster_version = roster_transaction.edition('catalog', at=at)
        return roster_version.marker, self.snapshots.load(roster_version)
