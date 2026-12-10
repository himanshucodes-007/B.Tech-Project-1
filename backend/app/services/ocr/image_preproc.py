import cv2
import numpy as np


def _deskew(gray: np.ndarray) -> np.ndarray:
    """Correct minor scan/camera tilt (+/- 15 degrees) using minAreaRect on dark text pixels."""
    coords = np.column_stack(np.where(gray < 200))
    if len(coords) < 50:
        return gray
    rect = cv2.minAreaRect(coords)
    angle = rect[-1]
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle
    if abs(angle) < 0.4 or abs(angle) > 15.0:
        return gray
    h, w = gray.shape[:2]
    center = (w // 2, h // 2)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(gray, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def preprocess_for_ocr(image_bytes: bytes) -> bytes:
    """Preprocess scanned medical document images with OpenCV before Tesseract OCR."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image bytes for OpenCV preprocessing.")

    # Upscale low-resolution photos/scans so small lab digits are crisp for Tesseract.
    h, w = img.shape[:2]
    if w < 1600:
        scale = min(2.5, 1800.0 / max(1, w))
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = _deskew(gray)

    # Bilateral filter suppresses paper grain while keeping digit edges sharp.
    denoised = cv2.bilateralFilter(gray, d=5, sigmaColor=50, sigmaSpace=50)

    # Local contrast normalization handles uneven smartphone lighting.
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised)

    # Adaptive Gaussian threshold produces clean black-on-white text for Tesseract.
    binary = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )

    ok, encoded = cv2.imencode(".png", binary)
    if not ok:
        raise ValueError("Failed to encode preprocessed PNG.")
    return encoded.tobytes()
