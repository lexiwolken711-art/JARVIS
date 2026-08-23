"""Folders -> searchable graph.

Walks a root directory of markdown files (simple `key: value` frontmatter
between `---` lines, then a body) and builds:
  - nodes: one per file, with type/title/tags/fields/body
  - edges: one per [[wikilink]] resolved against other files' titles

Read-only. Never writes here or anywhere outside memory/ (see memory.py).
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

WIKILINK_RE = re.compile(r"\[\[([^\]]+)\]\]")
FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.DOTALL)

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "am",
    "did", "do", "does", "what", "when", "where", "who", "why", "how",
    "say", "said", "about", "for", "to", "of", "in", "on", "at", "and",
    "or", "but", "with", "my", "me", "i", "you", "your", "it", "its",
    "that", "this", "there", "have", "has", "had", "can", "will", "would",
}


def slugify(title: str) -> str:
    s = title.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "untitled"


@dataclass
class Node:
    id: str          # relative file path, stable identity
    type: str
    title: str
    tags: list = field(default_factory=list)
    fields: dict = field(default_factory=dict)
    body: str = ""
    path: str = ""
    degree: int = 0  # filled in after edges are built


@dataclass
class Vault:
    root: Path
    nodes: dict            # id -> Node
    edges: list             # list of (id_a, id_b)
    by_title: dict          # lowercase title -> id
    errors: list             # files that failed to parse

    def get(self, node_id):
        return self.nodes.get(node_id)

    def neighbors(self, node_id):
        out = []
        for a, b in self.edges:
            if a == node_id:
                out.append(b)
            elif b == node_id:
                out.append(a)
        return out

    def top_hubs(self, n=10):
        return sorted(self.nodes.values(), key=lambda nd: nd.degree, reverse=True)[:n]

    def counts_by_type(self):
        counts = {}
        for nd in self.nodes.values():
            counts[nd.type] = counts.get(nd.type, 0) + 1
        return counts

    def search(self, query, limit=5):
        """Very small scorer: whole-word hits in title > tags > fields > body.
        Word-boundary matching (not substring) so "say" doesn't match "essay"."""
        q = query.lower().strip()
        if not q:
            return []
        raw_terms = [t for t in re.split(r"\W+", q) if t]
        terms = [t for t in raw_terms if t not in STOPWORDS and len(t) > 1]
        if not terms:
            terms = raw_terms
        scored = []
        for nd in self.nodes.values():
            score = 0.0
            title_l = nd.title.lower()
            body_l = nd.body.lower()
            tags_l = " ".join(nd.tags).lower()
            fields_l = " ".join(str(v).lower() for v in nd.fields.values())
            for t in terms:
                pattern = r"\b" + re.escape(t) + r"\b"
                if re.search(pattern, title_l):
                    score += 5
                if re.search(pattern, tags_l):
                    score += 3
                if re.search(pattern, fields_l):
                    score += 2
                if re.search(pattern, body_l):
                    score += 1
            if score > 0:
                scored.append((score, nd))
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[:limit]  # list of (score, Node), highest first


def _parse_frontmatter(text):
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    raw_fields, body = m.group(1), m.group(2)
    fields = {}
    for line in raw_fields.splitlines():
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        fields[key.strip()] = val.strip()
    return fields, body.strip()


def _parse_file(path: Path, rel_id: str):
    text = path.read_text(encoding="utf-8", errors="replace")
    fields, body = _parse_frontmatter(text)
    type_ = fields.pop("type", "note")
    title = fields.pop("title", path.stem)
    tags_raw = fields.pop("tags", "")
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
    return Node(id=rel_id, type=type_, title=title, tags=tags, fields=fields,
                body=body, path=str(path))


def build_vault(root) -> Vault:
    root = Path(root)
    nodes = {}
    errors = []
    if root.exists():
        for path in sorted(root.rglob("*.md")):
            rel_id = str(path.relative_to(root))
            try:
                nodes[rel_id] = _parse_file(path, rel_id)
            except Exception as exc:  # malformed file shouldn't kill indexing
                errors.append((rel_id, str(exc)))

    by_title = {nd.title.lower(): nd.id for nd in nodes.values()}

    edge_set = set()
    for nd in nodes.values():
        haystack = nd.body + "\n" + "\n".join(str(v) for v in nd.fields.values())
        for match in WIKILINK_RE.findall(haystack):
            target_id = by_title.get(match.strip().lower())
            if target_id and target_id != nd.id:
                edge_set.add(tuple(sorted((nd.id, target_id))))
    edges = list(edge_set)

    for a, b in edges:
        nodes[a].degree += 1
        nodes[b].degree += 1

    return Vault(root=root, nodes=nodes, edges=edges, by_title=by_title, errors=errors)


def print_report(vault: Vault):
    print(f"Indexed {len(vault.nodes)} notes, {len(vault.edges)} links from {vault.root}")
    if vault.errors:
        print(f"  ({len(vault.errors)} files failed to parse)")
    print("\nCounts by type:")
    for type_, count in sorted(vault.counts_by_type().items(), key=lambda x: -x[1]):
        print(f"  {type_:<12} {count}")
    print("\nTop hubs:")
    for nd in vault.top_hubs(10):
        print(f"  {nd.degree:>3} links  {nd.title}  ({nd.type})")


if __name__ == "__main__":
    import sys
    root = sys.argv[1] if len(sys.argv) > 1 else "demo"
    v = build_vault(root)
    print_report(v)
