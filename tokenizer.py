"""Unicode word boundaries and query clauses shared by both engines."""

import unicodedata as ud


def words(text):
    """Yield normalized terms and original character offsets."""
    start = None
    for i, char in enumerate(text):
        if char.isalnum() or (start is not None and ud.category(char).startswith("M")):
            if start is None:
                start = i
        elif start is not None:
            yield normalize(text[start:i]), start, i
            start = None
    if start is not None:
        yield normalize(text[start:]), start, len(text)


def normalize(word):
    return ud.normalize("NFKC", ud.normalize("NFKC", word).casefold())


def tokenize(text):
    return [word for word, _, _ in words(text)]


def parse(query):
    """AND together distinct words and double-quoted token sequences."""
    parts = query.split('"')
    if len(parts) % 2 == 0:
        raise ValueError("Close the quoted phrase.")
    clauses = []
    for i, part in enumerate(parts):
        terms = tokenize(part)
        if i % 2:
            if not terms:
                raise ValueError("Enter a non-empty quoted phrase.")
            clauses.append(tuple(terms))
        else:
            clauses.extend((term,) for term in terms)
    if not clauses:
        raise ValueError("Enter a non-empty word or phrase.")
    return tuple(dict.fromkeys(clauses))
