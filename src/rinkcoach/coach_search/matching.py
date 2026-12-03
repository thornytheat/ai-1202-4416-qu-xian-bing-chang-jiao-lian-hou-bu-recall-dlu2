from collections import Counter, defaultdict
from math import log1p

from ..lesson_requests.contracts import fold
from ..lesson_requests.service import token_values


def reversed_fields(coach_entries):
    index = defaultdict(dict)
    sizes = {}
    for listing in coach_entries:
        synopsis = Counter(token_values(listing.lesson_notes))
        heading = Counter(token_values(listing.lesson_name))
        tag_tokens = {word for text in listing.lesson_tags for word in token_values(text)}
        domain_terms = synopsis.keys() | heading.keys() | tag_tokens
        sizes[listing.roster_position] = len(domain_terms)
        for term in domain_terms:
            index[term][listing.roster_position] = min(3, synopsis[term] + heading[term] * 2 + (term in tag_tokens))
    return index, sizes


def lexical(postings, lengths, terms):
    numerators = defaultdict(float)
    seen = Counter()
    required = sorted(set(terms))
    if not required:
        return {}
    for word in required:
        coach_candidates = postings.get(word, {})
        if not coach_candidates:
            continue
        rarity = log1p(len(lengths) / (1 + len(coach_candidates)))
        for identity, strength in coach_candidates.items():
            seen[identity] += 1
            numerators[identity] += rarity * (1 + .25 * strength)
    return {doc: score * (seen[doc] / len(required)) ** 2 for doc, score in numerators.items()}


def fractions(postings, terms, identifiers):
    term_set = set(terms)
    if not term_set:
        return {}
    hits = Counter(coach_reference for word in term_set for coach_reference in postings.get(word, {}))
    return {coach_reference: hits[coach_reference] / len(term_set) for coach_reference in identifiers}


def fused(channels, group_size_permitted, base, limit):
    from heapq import nlargest
    from .contracts import valid_scores

    standings = defaultdict(dict)
    for channel, substitute_result in channels.items():
        valid = valid_scores(substitute_result, group_size_permitted)
        last = nlargest(limit, valid.values())
        if not last:
            continue
        rank = {}
        for index, score in enumerate(last, 1):
            rank.setdefault(score, index)
        for coach_ref, score in valid.items():
            if score in rank:
                standings[coach_ref][channel] = 1 / (base + rank[score])
    return standings


def secondary(lesson_case_terms, coach_entries, cue):
    def shingles(words):
        return set(zip(words, words[1:])) if len(words) > 1 else {(word,) for word in words}

    ordered = shingles(lesson_case_terms.terms) | shingles(lesson_case_terms.context_terms)
    coach_hits = {}
    for coach in coach_entries:
        contiguous = shingles(token_values(coach.lesson_name)) | shingles(token_values(coach.lesson_notes))
        shared = ordered & contiguous
        if shared:
            coach_hits[coach.roster_position] = len(shared) / (len(contiguous | ordered) or 1)
    return coach_hits

from functools import lru_cache


@lru_cache(maxsize=8)
def prepared(coach_entries, edition_key):
    return reversed_fields(coach_entries)


def channel_counts(by_identifier, flags):
    totals = dict.fromkeys(flags, 0)
    for votes in by_identifier.values():
        for channel in votes:
            totals[channel] += 1
    return totals


def inspect(lesson_case_terms, index, coach_ranked, documents):
    ranked_refs = {roster_row.roster_position for roster_row in coach_ranked}
    coaching = [lesson for lesson in documents if lesson.roster_position in ranked_refs]
    if not coaching:
        return {'coach_categories':{},'headcount_supported':0}
    groups = Counter(lesson.instructor_grade for lesson in coaching)
    maximum = max(lesson.class_places for lesson in coaching)
    return {'coach_categories':dict(groups),'headcount_supported':maximum}

def hit_spans(documents, coach_ranked, cue):
    # Show original title intervals without disclosing any text from hidden documents.
    from ..lesson_requests.service import tokenize

    by_ref = {roster_edition.roster_position:roster_edition for roster_edition in documents}
    words = set(cue)
    substitute_result = {}
    for hit in coach_ranked:
        title = by_ref[hit.roster_position].lesson_name
        material = {}
        for occurrence in tokenize(title):
            if occurrence.text not in words:
                continue
            interval = occurrence.start, occurrence.end
            material[interval] = title[interval[0]:interval[1]]
            if len(material) == 8:
                break
        if material:
            substitute_result[hit.roster_position] = [{'start':left,'end':right,'text':text}
                                      for (left,right),text in sorted(material.items())]
    return substitute_result
