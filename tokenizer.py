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


def parse_ranked(query: str) -> tuple[tuple, tuple[str, ...]]:
    """Separate standalone word* clauses from ordinary Week 2 clauses."""
    if len(query) > 32768:
        raise ValueError("Query exceeds 32768 characters.")
    parts = query.split('"')
    prefixes = []
    for i, part in enumerate(parts):
        if "*" not in part:
            continue
        if i % 2:
            raise ValueError("Prefixes must be outside quotes.")
        kept = []
        for item in part.split():
            if "*" not in item:
                kept.append(item)
                continue
            found = list(words(item))
            if (len(found) != 1 or found[0][1:] != (0, len(item)-1)
                    or not item.endswith("*") or len(found[0][0].encode()) > 16000):
                raise ValueError("Use a single word followed by * for a prefix.")
            prefixes.append(found[0][0])
        parts[i] = " ".join(kept)
    plain = '"'.join(parts)
    clauses = parse(plain) if not prefixes or '"' in plain or tokenize(plain) else ()
    prefixes = tuple(dict.fromkeys(prefixes))
    if sum(map(len, clauses)) + len(prefixes) > 128:
        raise ValueError("Use at most 128 query tokens.")
    return clauses, prefixes
