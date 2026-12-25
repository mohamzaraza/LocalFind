"""Document AND and same-line phrases over local UTF-8 snapshots."""

from time import perf_counter

from core import LineMatch, SearchResult, discover_files, make_excerpt, validate_directory
from tokenizer import parse, words


def read_documents(root, errors):
    validate_directory(root)
    for path in discover_files(root, lambda exc: errors.append(str(exc))):
        relative = path.relative_to(root)
        try:
            with path.open(encoding="utf-8-sig") as stream:
                lines = [line.rstrip("\n") for line in stream]
        except UnicodeDecodeError:
            errors.append(f"{relative}: invalid UTF-8")
        except OSError as exc:
            errors.append(str(exc))
        else:
            yield relative, lines


def append_hits(result, path, lines, hits):
    for number, spans in sorted(hits.items()):
        start, end = min(spans)
        excerpt = make_excerpt(lines[number - 1], start, end)
        result.matches.append(LineMatch(path, number, excerpt, len(spans)))


def brute_force(query, root):
    started = perf_counter()
    clauses = parse(query)
    result = SearchResult()
    for path, lines in read_documents(root, result.errors):
        found = set()
        hits = {}
        for number, line in enumerate(lines, 1):
            tokens = list(words(line))
            terms = tuple(token[0] for token in tokens)
            for clause in clauses:
                for pos in range(len(terms) - len(clause) + 1):
                    end = pos + len(clause)
                    if terms[pos:end] == clause:
                        found.add(clause)
                        hits.setdefault(number, []).append((tokens[pos][1], tokens[end-1][2]))
        if len(found) == len(clauses):
            append_hits(result, path, lines, hits)
    result.elapsed = perf_counter() - started
    return result


class Index:
    """Map term -> document ID -> line number -> token offset -> character span."""

    def __init__(self, root):
        started = perf_counter()
        self.documents = []
        self.postings = {}
        self.errors = []
        self.tokens = 0
        for doc, (path, lines) in enumerate(read_documents(root, self.errors)):
            self.documents.append((path, lines))
            for number, line in enumerate(lines, 1):
                for pos, (term, start, end) in enumerate(words(line)):
                    by_doc = self.postings.setdefault(term, {})
                    by_line = by_doc.setdefault(doc, {})
                    by_line.setdefault(number, {})[pos] = (start, end)
                    self.tokens += 1
        self.elapsed = perf_counter() - started

    def spans(self, doc, clause):
        first, *rest = [self.postings[term][doc] for term in clause]
        for number, positions in first.items():
            for pos, (start, end) in positions.items():
                for offset, following in enumerate(rest, 1):
                    span = following.get(number, {}).get(pos + offset)
                    if span is None:
                        break
                    end = span[1]
                else:
                    yield number, (start, end)

    def search(self, query):
        started = perf_counter()
        clauses = parse(query)
        result = SearchResult(errors=self.errors.copy())
        terms = {term for clause in clauses for term in clause}
        lists = sorted((self.postings.get(term, {}) for term in terms), key=len)
        candidates = set(lists[0])
        for postings in lists[1:]:
            candidates.intersection_update(postings.keys())
            if not candidates:
                break
        for doc in sorted(candidates):
            hits = {}
            for clause in clauses:
                matched = False
                for number, span in self.spans(doc, clause):
                    hits.setdefault(number, []).append(span)
                    matched = True
                if not matched:
                    break
            else:
                path, lines = self.documents[doc]
                append_hits(result, path, lines, hits)
        result.elapsed = perf_counter() - started
        return result
