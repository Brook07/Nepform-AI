"""Image validation and preprocessing for uploaded documents."""

import cv2
import numpy as np

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png"}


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
