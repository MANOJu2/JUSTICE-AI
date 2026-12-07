"""
ocr_service.py
---------------
Turns a noisy FIR photo/scan into usable text.

Pipeline (each step exists to counter a specific failure mode of phone-camera
scans of printed/typed police reports):

  1. Upscale    - Tesseract's LSTM engine wants ~300 DPI; phone photos of a
                   full page are often far below that, so small text becomes
                   unreadable. We upscale before anything else so downstream
                   filters have more pixels to work with.
  2. Denoise    - Photos of paper add sensor grain and JPEG artifacts that
                   confuse thresholding. Non-local-means denoising smooths
                   flat regions (paper) while preserving edges (glyphs).
  3. CLAHE      - FIR scans are frequently unevenly lit (shadow from a phone,
                   overhead light glare). Global contrast stretching would
                   blow out the lit half; CLAHE equalizes contrast locally.
  4. Adaptive   - A single global black/white threshold fails when lighting
     threshold   varies across the page. Adaptive (Gaussian) thresholding
                   recomputes the local threshold per neighborhood.
  5. Deskew     - Phone photos are rarely perfectly aligned; a few degrees of
                   rotation measurably hurts OCR accuracy.

If any step fails (e.g. OpenCV missing a codec) we fall back to raw text
extraction, since partial OCR is better than none.
"""
import logging

import cv2
import numpy as np
import pytesseract

logger = logging.getLogger(__name__)

# On Windows, if tesseract.exe isn't on PATH, uncomment and set this:
# pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def _upscale(img, target_width=2000):
    h, w = img.shape[:2]
    if w >= target_width:
        return img
    scale = target_width / float(w)
    return cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)


def _denoise(gray):
    return cv2.fastNlMeansDenoising(gray, h=10, templateWindowSize=7, searchWindowSize=21)


def _clahe(gray):
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    return clahe.apply(gray)


def _adaptive_threshold(gray):
    return cv2.adaptiveThreshold(
        gray, 255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        blockSize=31,
        C=15,
    )


def _deskew(img):
    """Estimate and correct small rotation using the minAreaRect of dark pixels."""
    coords = np.column_stack(np.where(img < 255))
    if coords.shape[0] < 50:
        return img
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle
    if abs(angle) < 0.3 or abs(angle) > 15:
        # Ignore negligible or clearly-wrong estimates (common on sparse text).
        return img
    (h, w) = img.shape[:2]
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def preprocess_image(image_path):
    """Run the full cleanup pipeline; returns a processed grayscale/binary image."""
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"Could not read image at {image_path}")

    img = _upscale(img)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    try:
        gray = _denoise(gray)
    except Exception:
        logger.warning("Denoise step failed, continuing without it", exc_info=True)

    try:
        gray = _clahe(gray)
    except Exception:
        logger.warning("CLAHE step failed, continuing without it", exc_info=True)

    try:
        thresh = _adaptive_threshold(gray)
    except Exception:
        logger.warning("Adaptive threshold failed, falling back to Otsu", exc_info=True)
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    try:
        thresh = _deskew(thresh)
    except Exception:
        logger.warning("Deskew step failed, continuing without it", exc_info=True)

    return thresh


def extract_text(image_path, lang="eng"):
    """
    Full OCR entrypoint. Returns raw extracted text (pre AI-cleanup).
    Tries the processed pipeline first; falls back to raw OCR on the
    original image if the processed version yields suspiciously little text.
    """
    processed = preprocess_image(image_path)
    config = "--oem 3 --psm 6"  # LSTM engine, assume a uniform block of text

    text = pytesseract.image_to_string(processed, lang=lang, config=config)

    if len((text or "").strip()) < 20:
        logger.info("Processed OCR produced little text, retrying on raw image")
        raw_img = cv2.imread(image_path)
        fallback_text = pytesseract.image_to_string(raw_img, lang=lang, config=config)
        if len(fallback_text.strip()) > len(text.strip()):
            text = fallback_text

    return text.strip()
