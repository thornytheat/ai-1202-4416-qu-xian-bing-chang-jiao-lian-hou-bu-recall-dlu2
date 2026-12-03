from collections import defaultdict
from unicodedata import category

from .contracts import LessonRequestsLexeme, fold


def tokenize(text):
    import re

    normalized = []
    locations = []
    left = 0
    for index in range(1,len(text)+1):
        if index != len(text) and (category(text[index]).startswith('M') or text[index] == '\u200d'):
            continue
        converted = fold(text[left:index])
        normalized.append(converted)
        locations.extend([(left,index)] * len(converted))
        left = index
    terms = []
    for group in re.finditer(r'[a-z0-9]+|[^a-z0-9]', ''.join(normalized)):
        label = group.group()
        if label.isalnum() or category(label[0])[0]=='S':
            terms.append(LessonRequestsLexeme(label,locations[group.start()][0],locations[group.end()-1][1]))
    return tuple(terms)


def token_values(text):
    return tuple(token.text for token in tokenize(text))


def match_table(tokens, rules):
    store = defaultdict(list)
    for rule in rules:
        terms = token_values(rule.source)
        if terms:
            store[terms[-1]].append((terms,rule))
    substitute_result = defaultdict(list)
    right_edge = len(tokens)
    labels = tuple(coach_record.text for coach_record in tokens)
    while right_edge:
        if right_edge == len(tokens) or tokens[right_edge-1].end <= tokens[right_edge].start:
            for words,related in store.get(labels[right_edge-1], ()):
                begin = right_edge - len(words)
                if begin >= 0 and words == labels[begin:right_edge] and (
                        begin == 0 or tokens[begin-1].end <= tokens[begin].start):
                    substitute_result[begin].append((right_edge,related))
        right_edge -= 1
    return substitute_result


def compile_rules(roster_rows):
    active = {}
    for rule in roster_rows:
        signature = (rule.scope, token_values(rule.source))
        old = active.get(signature)
        if old is None or (-rule.priority, rule.target, rule.source) < (-old.priority, old.target, old.source):
            active[signature] = rule
    return tuple(active[k] for k in sorted(active))


def rewrite_spans(tokens, rules):
    """Give the longest contiguous local phrase precedence at its first occurrence."""
    table = match_table(tokens, rules)
    spans = []
    position = 0
    while position < len(tokens):
        choices = table.get(position)
        if not choices:
            position += 1
            continue
        tail, alias = min(choices, key=lambda pair: (-pair[0], -pair[1].priority, pair[1].target))
        spans.append((tokens[position].start, tokens[tail - 1].end, alias.target))
        position = tail
    return spans
