"""
Optional image preprocessing before OCR (FREE — OpenCV).

Improves contrast and sharpness for photographed documents.
"""
import io

import cv2
import numpy as np
from PIL import Image


def preprocess_image(image_bytes: bytes) -> bytes:
    """
    Apply grayscale, denoise, and adaptive thresholding to improve OCR accuracy.

    Returns processed image as PNG bytes.
    """
    return preprocess_image_mode(image_bytes, mode="adaptive_threshold")


def preprocess_image_mode(image_bytes: bytes, mode: str = "adaptive_threshold") -> bytes:
    """
    Preprocess a document image using one of three OpenCV strategies:
      - adaptive_threshold: grayscale + denoise + Gaussian adaptive threshold
      - contrast_denoise: grayscale + CLAHE contrast boost + light denoising
      - upscale_sharpen: 1.5x bicubic upscale + unsharp mask for small/blurry text

    Returns processed image as PNG bytes (or original bytes if decoding fails).
    """
    nparr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        return image_bytes

    if mode == "contrast_denoise":
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        result = cv2.fastNlMeansDenoising(enhanced, None, 8, 7, 21)
    elif mode == "upscale_sharpen":
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape[:2]
        # Avoid runaway memory growth on very large photos
        if max(h, w) < 2600:
            gray = cv2.resize(gray, (int(w * 1.5), int(h * 1.5)), interpolation=cv2.INTER_CUBIC)
        blur = cv2.GaussianBlur(gray, (0, 0), 1.5)
        result = cv2.addWeighted(gray, 1.5, blur, -0.5, 0)
    else:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        denoised = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
        result = cv2.adaptiveThreshold(
            denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2
        )

    pil_img = Image.fromarray(result)
    buffer = io.BytesIO()
    pil_img.save(buffer, format="PNG")
    return buffer.getvalue()
