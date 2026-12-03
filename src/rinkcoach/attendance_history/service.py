from .history import freshness, partition_observations, reconcile, select, selection_counts


class AttendanceHistoryObservations:
    def __init__(self, settings):
        self.settings = settings

    def append(self, roster_transaction, assignment_sheet_form):
        latest = roster_transaction.edition('observations')
        roster_rows, assignment_sheet_rejects = reconcile(latest.value or (), assignment_sheet_form.get('rows'))
        actual = roster_transaction.append('observations', assignment_sheet_form.get('expected_generation'), assignment_sheet_form.get('effective_at'), roster_rows)
        return {'edition': actual.marker, 'stored': len(roster_rows), 'rejected': assignment_sheet_rejects}

    def at(self, roster_transaction, coach_entries, as_of):
        reading = roster_transaction.edition('observations',at=as_of)
        sources = partition_observations(reading,coach_entries)
        def evaluate(coach):
            return coach.roster_position,select(sources[coach.roster_position],as_of,coach.historic_punctuality,self.settings)

        return reading.marker,dict(map(evaluate,coach_entries))
