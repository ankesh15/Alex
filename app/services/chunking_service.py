from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import settings
from app.services.document_processor import text_blocks


class ChunkingService:
    @staticmethod
    def split_pages(pages: list[dict], chunk_size: int | None = None, chunk_overlap: int | None = None) -> list[dict]:
        size = settings.CHUNK_SIZE if chunk_size is None else chunk_size
        overlap = settings.CHUNK_OVERLAP if chunk_overlap is None else chunk_overlap
        if size <= 0 or not 0 <= overlap < size:
            raise ValueError("Chunk overlap must be nonnegative and smaller than the chunk size.")
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=size, chunk_overlap=overlap, separators=["\n\n", "\n", " ", ""], add_start_index=True,
        )
        chunks, headings = [], []
        for page in pages:
            if page.get("outline"):
                headings = list(page["outline"])
            blocks = page.get("blocks")
            if blocks is None:
                blocks = text_blocks(page.get("text") or "")
            section_blocks = []
            for block in blocks:
                text = (block["text"] or "").replace("\x00", "").strip()
                if not text:
                    continue
                level = block.get("level")
                if level:
                    _append_chunks(chunks, splitter, section_blocks, headings, page.get("page_number"))
                    section_blocks = []
                    headings = [(depth, name) for depth, name in headings if depth < level]
                    headings.append((level, text))
                else:
                    section_blocks.append((text, block.get("box")))
            _append_chunks(chunks, splitter, section_blocks, headings, page.get("page_number"))
        if not chunks and headings and pages[-1].get("page_number") is None:
            _append_chunks(chunks, splitter, [(headings[-1][1], None)], headings, pages[-1].get("page_number"))
        return chunks


def _append_chunks(chunks, splitter, blocks, headings, page_number):
    if not blocks:
        return
    section = " › ".join(text for _, text in headings)[:1024] or None
    body = "\n\n".join(text for text, _ in blocks)
    located, offset = [], 0
    for text, box in blocks:
        if box:
            located.append((offset, offset + len(text), box))
        offset += len(text) + 2
    for split in splitter.create_documents([body]):
        content = split.page_content
        start = split.metadata["start_index"]
        end = start + len(content)
        boxes = [box for first, last, box in located if start >= 0 and start <= first and last <= end][:48]
        chunks.append({"chunk_index": len(chunks), "content": content, "page_number": page_number,
                       "section": section, "location": {"boxes": boxes} if boxes else None})
