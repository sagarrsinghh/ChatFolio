from io import BytesIO
import logging

from fastapi import APIRouter, File, HTTPException, UploadFile
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.schemas.jd_matcher import JDMatchPDFResponse, JDMatchRequest, JDMatchResponse
from app.services.resume_matcher import match_resume_with_jd

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/match", response_model=JDMatchResponse)
def match_job_description(request: JDMatchRequest):
    try:
        return match_resume_with_jd(request.job_description)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error
    except Exception as error:
        logger.exception("JD Matcher error: %s", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail="Unable to analyze this job description right now."
        ) from error


@router.post("/match-pdf", response_model=JDMatchPDFResponse)
async def match_job_description_pdf(file: UploadFile = File(...)):
    try:
        filename = (file.filename or "").strip()
        if filename and not filename.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=400,
                detail="Please upload a valid PDF file (.pdf)."
            )

        # Read a maximum of 5 MB plus one byte to detect oversized files.
        pdf_bytes = await file.read(5 * 1024 * 1024 + 1)
        if len(pdf_bytes) > 5 * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail="PDF is too large. Maximum size is 5 MB."
            )
        if not pdf_bytes:
            raise HTTPException(
                status_code=400,
                detail="The uploaded PDF is empty."
            )
        if not pdf_bytes.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is not a valid PDF document."
            )

        reader = PdfReader(BytesIO(pdf_bytes))
        if reader.is_encrypted:
            raise HTTPException(
                status_code=400,
                detail="Encrypted PDFs are not supported."
            )
        if len(reader.pages) > 50:
            raise HTTPException(
                status_code=400,
                detail="PDF cannot contain more than 50 pages."
            )
        extracted_text = "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        ).strip()
        if len(extracted_text) < 50:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Could not extract enough text from this PDF. "
                    "Try a text-based PDF instead of a scanned document."
                )
            )
        result = match_resume_with_jd(extracted_text)
        # Include the uploaded filename in the response.
        return {
            **result,
            "source_filename": filename or None,
        }
    except HTTPException:
        raise
    except PdfReadError as error:
        raise HTTPException(
            status_code=400,
            detail="Could not read this PDF file. Please ensure it is not corrupted."
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error
    except Exception as error:
        logger.exception("JD PDF Matcher error: %s", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail="Unable to analyze this PDF right now."
        ) from error
    finally:
        await file.close()
