"""Extract text in a separate process with bounded pages, output and runtime."""
import io
import json
import sys

from pypdf import PdfReader


def extract(data):
    reader = PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted or len(reader.pages) > 60:
        raise ValueError("Unsupported PDF")
    pages = []
    total = 0
    for page in reader.pages:
        content = page.extract_text() or ""
        total += len(content)
        if total > 180000:
            raise ValueError("Document too long")
        pages.append(content)
    return pages


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (512*1024**2, 512*1024**2))
    print(json.dumps(extract(sys.stdin.buffer.read())))
