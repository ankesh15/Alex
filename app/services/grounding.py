import json
import re

from markdown_it import MarkdownIt

INSUFFICIENT_CONTEXT_MESSAGE = (
    "I couldn't find enough relevant information in the uploaded documents to answer this question."
)
CLARIFICATION_MESSAGE = (
    "Which document, section, or topic are you referring to? Please clarify so I can find supporting evidence."
)
CITATIONS = re.compile(r"\[(S\d+(?:\s*,\s*S\d+)*)\]", re.IGNORECASE)
CITATION_PREFIX = re.compile(r"\[(?:S\d*(?:\s*,\s*(?:S\d*)?)*)?", re.IGNORECASE)
_MARKDOWN = MarkdownIt("commonmark").enable(["table", "strikethrough"])


def _visible_labels(answer):
    for block in _MARKDOWN.parse(answer):
        in_link = False
        for token in block.children or ():
            if token.type == "link_open":
                in_link = True
            elif token.type == "link_close":
                in_link = False
            elif token.type == "text" and not in_link:
                yield from (match[1] for match in CITATIONS.finditer(token.content))


def render_source(chunk, number):
    # JSON isolates source labels from untrusted content, headings and filenames.
    return json.dumps({"source": f"S{number}", "document": chunk.get("filename", "Unknown"),
                       "section": chunk.get("section"), "page": chunk.get("page_number"),
                       "text": chunk.get("content", "").strip()}, ensure_ascii=False)


def citations_for(chunks):
    citations = []
    for index, chunk in enumerate(chunks, 1):
        if chunk.get("source_type") == "web":
            citations.append({"label": f"S{index}", "source_type": "web", "chunk_id": chunk["chunk_id"],
                              "filename": chunk["filename"], "url": chunk["url"],
                              "retrieved_at": chunk["retrieved_at"], "quote": chunk["content"][:1200]})
            continue
        score = chunk.get("similarity_score")
        if score is None:
            distance = chunk.get("distance")
            score = max(0.0, round(1 - distance, 4)) if distance is not None else 0.0
        citations.append({
            "label": f"S{index}", "document_id": chunk["document_id"], "filename": chunk["filename"],
            "file_type": chunk.get("file_type"), "page_number": chunk.get("page_number"),
            "chunk_id": chunk["chunk_id"],
            "section": chunk.get("section"), "index_version": chunk.get("index_version", 0),
            "location": chunk.get("location"), "quote": chunk.get("content", "")[:1200],
            "relevance_score": float(score),
        })
    return citations


class CitationStream:
    """Do not forward invented markers, including markers split across SSE chunks."""

    def __init__(self, citations):
        self.sources = {citation["label"]: citation for citation in citations}
        self.used = {}
        self.pending = ""

    def push(self, fragment, *, final=False):
        text = self.pending + fragment
        self.pending = ""
        bracket = text.rfind("[")
        if not final and bracket >= 0 and len(text) - bracket <= 120 and CITATION_PREFIX.fullmatch(text[bracket:]):
            text, self.pending = text[:bracket], text[bracket:]

        def replace(match):
            labels = (label.strip().upper() for label in match[1].split(","))
            valid = list(dict.fromkeys(label for label in labels if label in self.sources))
            for label in valid:
                self.used[label] = self.sources[label]
            return " ".join(f"[{label}]" for label in valid)

        return CITATIONS.sub(replace, text)

    def finalize(self, answer):
        visible = dict.fromkeys(_visible_labels(answer)) if self.used else {}
        citations = [self.used[label] for label in visible if label in self.used]
        if not citations or not answer.strip() or INSUFFICIENT_CONTEXT_MESSAGE in answer:
            return INSUFFICIENT_CONTEXT_MESSAGE, [], "NO_CONTEXT"
        return answer.strip(), citations, "SUCCESS"


def validate_answer(answer, citations):
    stream = CitationStream(citations)
    return stream.finalize(stream.push(answer, final=True))
