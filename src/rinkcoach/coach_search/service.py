from ..storage import fingerprint
from .contracts import CoachSearchMatch, CoachSearchRetrieval
from .matching import channel_counts, fractions, fused, hit_spans, inspect, lexical, prepared, secondary


class CoachSearchFinder:
    def __init__(self, settings):
        self.settings = settings

    def search(self, lesson_case_terms, coach_entries, versions):
        # The key describes the filtered index, not any hidden documents or other requests.
        cue = tuple(dict.fromkeys((*lesson_case_terms.terms, *lesson_case_terms.context_terms)))
        support = [coach.roster_position for coach in coach_entries]
        context = fingerprint({'query': cue, 'index_inputs': versions, 'eligible': sorted(support)})
        if not coach_entries:
            return CoachSearchRetrieval((), context, {}, 'all_candidates_filtered')
        postings, lengths = prepared(tuple(coach_entries), fingerprint(versions))
        phrase = lexical(postings, lengths, cue)
        extra = secondary(lesson_case_terms, coach_entries, cue)
        head = self.settings['per_channel']
        channels = {'terms': phrase, 'phrase_chain': extra}
        if lesson_case_terms.context_terms and not set(lesson_case_terms.context_terms) <= set(lesson_case_terms.terms):
            channels['prior_turn'] = lexical(postings, lengths, lesson_case_terms.context_terms)
        return self.combine(channels, set(support), (postings,lengths), cue, context, head, lesson_case_terms, coach_entries)

    def combine(self, channels, group_size_permitted, index, cue, context, head, lesson_case_terms, coach_entries):
        roster_rows = fused(channels, group_size_permitted, self.settings['rrf_floor'], head)
        portion = fractions(index[0], cue, roster_rows)
        picks = []
        for coach_reference, values in roster_rows.items():
            relevance = sum(values[channel] * self.settings['weights'].get(channel, 1.0) for channel in values)
            picks.append(CoachSearchMatch(coach_reference, tuple(sorted(values.items())), relevance, portion.get(coach_reference, 0.0)))
        picks.sort(key=lambda item: (-item.relevance, -item.coverage, item.roster_position))
        assignment_sheet_issued = tuple(picks[:self.settings['candidate_limit']])
        counts = channel_counts(roster_rows, channels)
        return CoachSearchRetrieval(assignment_sheet_issued, context, counts, None if assignment_sheet_issued else 'no_relevant_terms',
                         inspect(lesson_case_terms,index,assignment_sheet_issued,coach_entries) | {'title_matches':hit_spans(coach_entries,assignment_sheet_issued,cue)})
