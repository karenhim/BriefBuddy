"""Letter file -> plain text.

  .txt               read as is
  .pdf               text layer via pypdf; scanned PDFs (no text layer) go to the vision model
  .jpg .png .webp    vision model transcribes the photo (downscaled first to save tokens)

Tesseract is not used: the laptop-friendly path is the hosted vision model.
"""
import base64
import io
from pathlib import Path

from config import CONFIG

IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
               ".webp": "image/webp"}
MAX_EDGE = 1568          # larger images are downscaled by the API anyway
MIN_PDF_TEXT = 50        # fewer characters than this = scanned PDF

PROMPT = ("Transcribe the full text of this German letter exactly as written, keeping line "
          "breaks. Output only the text, no comments.")


def _image_block(path):
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.standard_b64encode(buf.getvalue()).decode()}}


def _pdf_block(path):
    return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
            "data": base64.standard_b64encode(Path(path).read_bytes()).decode()}}


def _transcribe(block, llm):
    reply = llm(model=CONFIG["models"]["ocr"], max_tokens=8000, effort="low", purpose="ocr",
                messages=[{"role": "user", "content": [block, {"type": "text", "text": PROMPT}]}])
    return reply.text


def read_letter(path, llm):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return path.read_text(encoding="utf-8")
    if suffix == ".pdf":
        from pypdf import PdfReader

        text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        return text if len(text.strip()) >= MIN_PDF_TEXT else _transcribe(_pdf_block(path), llm)
    if suffix in IMAGE_TYPES:
        return _transcribe(_image_block(path), llm)
    raise ValueError(f"Unsupported file type {suffix}: use .txt, .pdf, .jpg, .png or .webp")
