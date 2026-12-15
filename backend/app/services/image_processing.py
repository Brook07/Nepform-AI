"""Image validation and preprocessing for uploaded documents."""

import cv2
import numpy as np

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png"}
PDF_CONTENT_TYPE = "application/pdf"


class ImageValidationError(ValueError):
    """Raised when an upload is not a supported, safe raster image."""


def decode_image(image_bytes: bytes, content_type: str | None) -> np.ndarray:
    """Validate and decode an allowed image without changing its pixels."""
    if len(image_bytes) > MAX_UPLOAD_BYTES:
        raise ImageValidationError("Image exceeds the 10 MB upload limit")
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise ImageValidationError("Only JPEG and PNG images are supported")
    if not image_bytes:
        raise ImageValidationError("Uploaded file is empty")
    if content_type == "image/png" and not image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ImageValidationError("File extension/type does not match PNG content")
    if content_type == "image/jpeg" and not image_bytes.startswith(b"\xff\xd8\xff"):
        raise ImageValidationError("File extension/type does not match JPEG content")

    encoded = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if image is None:
        raise ImageValidationError("File is not a valid JPEG or PNG image")
    height, width = image.shape[:2]
    if height * width > MAX_IMAGE_PIXELS:
        raise ImageValidationError("Image dimensions exceed the 40 megapixel limit")

    return image


def decode_document_image(document_bytes: bytes, content_type: str | None) -> tuple[np.ndarray, str]:
    """Decode a supported image or rasterize the first page of a PDF for OCR."""
    if content_type != PDF_CONTENT_TYPE:
        return decode_image(document_bytes, content_type), content_type or ""
    if len(document_bytes) > MAX_UPLOAD_BYTES:
        raise ImageValidationError("Document exceeds the 10 MB upload limit")
    if not document_bytes.startswith(b"%PDF-"):
        raise ImageValidationError("File content does not match PDF type")
    try:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(document_bytes)
        if not len(pdf):
            raise ImageValidationError("PDF contains no pages")
        page = pdf[0]
        width, height = page.get_size()
        scale = min(2.0, (MAX_IMAGE_PIXELS / max(width * height, 1)) ** 0.5)
        bitmap = page.render(scale=scale)
        rgb = np.asarray(bitmap.to_pil().convert("RGB"))
        image = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        pdf.close()
    except ImageValidationError:
        raise
    except Exception as exc:
        raise ImageValidationError("Could not render the first page of this PDF") from exc
    if image.size == 0 or image.shape[0] * image.shape[1] > MAX_IMAGE_PIXELS:
        raise ImageValidationError("PDF page dimensions exceed the 40 megapixel limit")
    return image, "image/png"


def preprocess_document_for_ocr(document_bytes: bytes, content_type: str | None) -> tuple[np.ndarray, bytes, str]:
    """Return the OCR image, vision image bytes and their MIME type."""
    image, image_type = decode_document_image(document_bytes, content_type)
    if content_type == PDF_CONTENT_TYPE:
        success, encoded = cv2.imencode(".png", image)
        if not success:
            raise ImageValidationError("Could not prepare this document image")
        rendered = encoded.tobytes()
        return preprocess_for_ocr(rendered, "image/png"), rendered, "image/png"
    return preprocess_for_ocr(document_bytes, content_type), document_bytes, image_type


def decode_and_preprocess(image_bytes: bytes, content_type: str | None) -> np.ndarray:
    """Decode an allowed image and return a deskewed, binarized grayscale image."""
    image = decode_image(image_bytes, content_type)
    grayscale = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    denoised = cv2.medianBlur(grayscale, 3)
    thresholded = cv2.threshold(
        denoised, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )[1]
    deskewed = _deskew(thresholded)
    return cv2.cvtColor(deskewed, cv2.COLOR_GRAY2BGR)


def preprocess_for_ocr(
    image_bytes: bytes,
    content_type: str | None,
    *,
    denoise: bool = True,
    deskew: bool = True,
) -> np.ndarray:
    """Prepare a copy for OCR without resizing or binarizing fine Devanagari text.

    The validated source image is left intact. No aspect-ratio heuristics are
    used, and large A4 scans keep their original pixel dimensions.
    """
    image = decode_image(image_bytes, content_type)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    if denoise:
        gray = cv2.medianBlur(gray, 3)
    if deskew:
        thresholded = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        foreground = cv2.findNonZero(255 - thresholded)
        if foreground is not None and len(foreground) >= 20:
            angle = cv2.minAreaRect(foreground)[-1]
            angle = -(90 + angle) if angle < -45 else -angle
            if 0.5 <= abs(angle) <= 15:
                height, width = gray.shape[:2]
                matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
                gray = cv2.warpAffine(
                    gray, matrix, (width, height), flags=cv2.INTER_CUBIC,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=255,
                )
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def _deskew(image: np.ndarray) -> np.ndarray:
    """Correct small page rotations using the foreground pixel angle."""
    foreground = cv2.findNonZero(255 - image)
    if foreground is None or len(foreground) < 20:
        return image

    angle = cv2.minAreaRect(foreground)[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    if abs(angle) < 0.5 or abs(angle) > 15:
        return image

    height, width = image.shape[:2]
    center = (width / 2, height / 2)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(
        image,
        matrix,
        (width, height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=255,
    )
