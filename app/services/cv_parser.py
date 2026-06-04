import io
import pdfplumber
from docx import Document
from fastapi import UploadFile, HTTPException


SUPPORTED_TYPES = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/msword": "doc",
    "text/plain": "txt",
}


async def parse_cv(file: UploadFile) -> str:
    content_type = file.content_type or ""
    file_ext = (file.filename or "").lower().split(".")[-1]

    raw_bytes = await file.read()

    if content_type == "application/pdf" or file_ext == "pdf":
        return _parse_pdf(raw_bytes)
    elif content_type in (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ) or file_ext == "docx":
        return _parse_docx(raw_bytes)
    elif file_ext == "txt" or content_type == "text/plain":
        return raw_bytes.decode("utf-8", errors="ignore")
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {content_type or file_ext}. Use PDF, DOCX, or TXT.",
        )


def _parse_pdf(raw_bytes: bytes) -> str:
    text_parts = []
    with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    result = "\n".join(text_parts).strip()
    if not result:
        raise HTTPException(status_code=400, detail="Could not extract text from PDF. Ensure it is not a scanned image.")
    return result


def _parse_docx(raw_bytes: bytes) -> str:
    doc = Document(io.BytesIO(raw_bytes))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    result = "\n".join(paragraphs).strip()
    if not result:
        raise HTTPException(status_code=400, detail="Could not extract text from DOCX file.")
    return result
