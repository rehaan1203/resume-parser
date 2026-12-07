"""File upload and parsing routes."""
import io
import zipfile
from fastapi import APIRouter, UploadFile, File, HTTPException, status, Depends
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from pypdf.errors import FileNotDecryptedError
from app.utils.pdf_parser import PDFParser
from app.utils.jd_extractor import JDExtractor
from app.utils.logger import logger

router = APIRouter()

@router.post(
    "/upload/resume",
    summary="Upload and parse resume PDF or DOCX"
)
async def upload_resume(
    file: UploadFile = File(..., description="PDF or DOCX file")
):
    """Upload a PDF or DOCX file and extract text."""
    # Validate file type (case-insensitive)
    filename = (file.filename or "").lower()
    if not (filename.endswith('.pdf') or filename.endswith('.docx')):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF and DOCX files are supported"
        )
    
    try:
        # Read file
        contents = await file.read()
        
        if len(contents) > 5 * 1024 * 1024:  # 5MB limit
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File size exceeds 5MB limit"
            )
        
        if filename.endswith('.docx'):
            doc = Document(io.BytesIO(contents))
            parts = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text and cell.text.strip())
                    if row_text:
                        parts.append(row_text)
            text = "\n".join(parts).strip()
            sections = {}
            metadata = {"pages": 1}
        else:
            # Parse PDF
            parser = PDFParser()
            text = await parser.extract_text(contents)
            sections = await parser.extract_sections(contents)
            metadata = await parser.extract_metadata(contents)
        
        if not text:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No selectable text found in file (if PDF, it may be a scanned image). Please paste the text or upload a text-based PDF/DOCX."
            )
        
        return {
            "filename": file.filename,
            "text": text,
            "sections": sections,
            "metadata": metadata,
            "characters": len(text),
            "words": len(text.split()),
            "pages": metadata.get("pages", 0)
        }
        
    except HTTPException:
        raise
    except (PackageNotFoundError, zipfile.BadZipFile, FileNotDecryptedError) as e:
        logger.warning(f"Corrupt or password-protected upload rejected: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Corrupt or password-protected file. Please upload an unencrypted PDF or DOCX."
        )
    except Exception as e:
        logger.error(f"File upload failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process uploaded PDF file."
        )

@router.post(
    "/upload/jd",
    summary="Extract job description from URL"
)
async def extract_jd(
    url: str,
    parser: JDExtractor = Depends()
):
    """Extract job description from a URL."""
    try:
        result = await parser.extract(url)
        
        if not result:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Could not extract job description from URL"
            )
        
        return result

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"JD extraction failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to extract job description from URL."
        )
