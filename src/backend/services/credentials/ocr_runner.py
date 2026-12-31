"""Run with a separate Python 3.11 environment. stdin PNG -> stdout JSON only."""

import contextlib
import io
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path


def main():
    # Runtime inference is offline. Download models explicitly during setup, before personal files are used.
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(Path(sys.prefix) / "models"))
    models = Path(os.environ.get("CREDENTIAL_OCR_MODELS", str(Path(sys.prefix) / "models/official_models")))
    detector = models / "PP-OCRv3_mobile_det"
    recognizer = models / "latin_PP-OCRv3_mobile_rec"
    if not detector.is_dir() or not recognizer.is_dir():
        raise RuntimeError("OCR models not installed; run the documented model setup first")
    with contextlib.redirect_stdout(sys.stderr):
        import cv2
        import numpy as np
        import paddleocr
        from PIL import Image

        model = paddleocr.PaddleOCR(
            device="cpu", cpu_threads=2,
            text_detection_model_name="PP-OCRv3_mobile_det", text_recognition_model_name="latin_PP-OCRv3_mobile_rec",
            text_detection_model_dir=str(detector), text_recognition_model_dir=str(recognizer),
            use_doc_orientation_classify=False, use_doc_unwarping=False,
            use_textline_orientation=False,
        )
        image = np.array(Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGB"))[:, :, ::-1]
        lines = []

        def predict(source, variant="base", *, y_offset=0, scale=1.0):
            for result in model.predict(source):
                data = result.json
                if isinstance(data, str):
                    data = json.loads(data)
                data = data.get("res", data)
                for text, score, box in zip(data["rec_texts"], data["rec_scores"], data["rec_polys"], strict=True):
                    mapped = [[float(point[0]) / scale, float(point[1]) / scale + y_offset] for point in box]
                    lines.append({"text": text, "confidence": float(score), "bbox": mapped, "variant": variant})

        predict(image)

        # Legacy certificates print the licence number in faint red over a dotted
        # guide.  Full-page OCR often sees the guide as punctuation or misses the
        # number entirely.  A bounded header pass enlarges that region and makes
        # red ink dark while retaining the black label and suffix.
        height, width = image.shape[:2]
        header_height = max(1, int(height * 0.31))
        header = image[:header_height]
        blue, green, red = cv2.split(header)
        gray = cv2.cvtColor(header, cv2.COLOR_BGR2GRAY)
        red_ink = (red.astype(np.int16) - np.maximum(green, blue).astype(np.int16)) > 12
        enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        enhanced[red_ink] = 0
        enhanced = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)
        header_scale = max(1.0, 1500.0 / width)
        if header_scale > 1.0:
            enhanced = cv2.resize(enhanced, None, fx=header_scale, fy=header_scale,
                                  interpolation=cv2.INTER_CUBIC)
        before_header = len(lines)
        predict(enhanced, "header-red-enhanced", scale=header_scale)
        # Keep this extra pass narrow: only header labels, numbers and CCHN
        # suffixes are useful downstream. This prevents duplicate body text.
        lines[before_header:] = [line for line in lines[before_header:]
                                 if (re.search(r"\d{5,10}", re.sub(r"[.\s]", "", line["text"]))
                                     or "cchn" in re.sub(r"[^a-z]", "", line["text"].lower())
                                     or re.match(r"^\s*s[oố6]\b", line["text"], re.I))]

        # A tighter band prevents the large red title from dominating text
        # detection on high-resolution scans. Coordinates are mapped back to
        # the original page so the deterministic layout rules still apply.
        band_top = int(header_height * 0.30)
        band_bottom = int(header_height * 0.53)
        band = enhanced[int(band_top * header_scale):int(band_bottom * header_scale)]
        band_scale = max(1.0, 1800.0 / width)
        if band_scale != header_scale:
            relative_scale = band_scale / header_scale
            band = cv2.resize(band, None, fx=relative_scale, fy=relative_scale,
                              interpolation=cv2.INTER_CUBIC)
        before_band = len(lines)
        predict(band, "license-band-red-enhanced", y_offset=band_top, scale=band_scale)
        lines[before_band:] = [line for line in lines[before_band:]
                               if (re.search(r"\d{5,10}", re.sub(r"[.\s]", "", line["text"]))
                                   or "cchn" in re.sub(r"[^a-z]", "", line["text"].lower())
                                   or re.match(r"^\s*s[oố6]\b", line["text"], re.I))]

        # If detection still misses the faint number, recognize a few tightly
        # bounded line crops without text detection. Publish a candidate only
        # when at least two independent crops agree; the rule layer still marks
        # it for human confirmation when the suffix was not read.
        header_has_number = any(re.search(r"(?<!\d)\d{5,10}(?!\d)", re.sub(r"[.\s]", "", line["text"]))
                                for line in lines if max(point[1] for point in line["bbox"]) < height * 0.31)
        if not header_has_number:
            recognizer = paddleocr.TextRecognition(
                model_name="latin_PP-OCRv3_mobile_rec", model_dir=str(recognizer), device="cpu"
            )
            crops = [
                (0.105, 0.150, 0.165, 0.300, "raw"),
                (0.105, 0.155, 0.170, 0.300, "raw"),
                (0.110, 0.150, 0.165, 0.300, "otsu"),
            ]
            candidates = []
            for y1, y2, x1, x2, preprocessing in crops:
                crop = image[int(height * y1):int(height * y2), int(width * x1):int(width * x2)]
                if preprocessing == "otsu":
                    crop_gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                    cb, cg, cr = cv2.split(crop)
                    crop_gray[(cr.astype(np.int16) - np.maximum(cg, cb).astype(np.int16)) > 8] = 0
                    crop = cv2.cvtColor(cv2.threshold(
                        crop_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
                    )[1], cv2.COLOR_GRAY2BGR)
                direct = next(iter(recognizer.predict(crop))).json["res"]
                found = re.search(r"(?<!\d)(\d{5,10})(?=\D|$)", direct["rec_text"])
                if found and float(direct["rec_score"]) >= 0.75:
                    candidates.append((found.group(1), float(direct["rec_score"])))
            if candidates:
                number, votes = Counter(value for value, _ in candidates).most_common(1)[0]
                support = [score for value, score in candidates if value == number]
                if votes >= 2:
                    lines.append({
                        "text": number,
                        "confidence": sum(support) / len(support),
                        "bbox": [[width * 0.165, height * 0.105], [width * 0.300, height * 0.105],
                                 [width * 0.300, height * 0.155], [width * 0.165, height * 0.155]],
                        "variant": "license-number-consensus",
                    })
    print(json.dumps({"engine": f"paddleocr/{paddleocr.__version__}", "lines": lines}, ensure_ascii=True))


if __name__ == "__main__":
    main()
