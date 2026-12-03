from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple
import urllib.request
import cv2
import numpy as np
from PIL import Image

from config.settings import get_project_root


FACE_DETECTOR_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_detector/"
    "blaze_face_short_range/float16/1/blaze_face_short_range.tflite"
)


@dataclass(frozen=True)
class FaceBox:
    x: int
    y: int
    width: int
    height: int
    confidence: float

    @property
    def center(self) -> Tuple[float, float]:
        return (self.x + self.width / 2.0, self.y + self.height / 2.0)

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def right(self) -> int:
        return self.x + self.width


@dataclass
class FaceAnalysisResult:
    faces: List[FaceBox]
    primary_face: Optional[FaceBox]
    warnings: List[str]
    guidance: str
    detector_used: str

    @property
    def face_count(self) -> int:
        return len(self.faces)


def _get_cached_blaze_model() -> Optional[Path]:
    models_dir = get_project_root() / ".models"
    models_dir.mkdir(parents=True, exist_ok=True)
    model_path = models_dir / "blaze_face_short_range.tflite"
    if model_path.exists() and model_path.stat().st_size > 10_000:
        return model_path
    try:
        urllib.request.urlretrieve(FACE_DETECTOR_MODEL_URL, str(model_path))
        if model_path.exists() and model_path.stat().st_size > 10_000:
            return model_path
    except Exception:
        return None
    return None


def _detect_with_mediapipe_tasks(rgb: np.ndarray, min_confidence: float) -> Optional[List[FaceBox]]:
    try: 
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision
    except Exception:
        return None

    model_path = _get_cached_blaze_model()
    if model_path is None:
        return None

    try:
        base_options = mp_python.BaseOptions(model_asset_path=str(model_path))
        options = mp_vision.FaceDetectorOptions(
            base_options=base_options,
            running_mode=mp_vision.RunningMode.IMAGE,
            min_detection_confidence=min_confidence,
        )
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        with mp_vision.FaceDetector.create_from_options(options) as detector:
            detection_result = detector.detect(mp_image)

        boxes: List[FaceBox] = []
        for det in detection_result.detections or []:
            bbox = det.bounding_box
            score = float(det.categories[0].score) if det.categories else min_confidence
            boxes.append(
                FaceBox(
                    x=max(0, int(bbox.origin_x)),
                    y=max(0, int(bbox.origin_y)),
                    width=max(1, int(bbox.width)),
                    height=max(1, int(bbox.height)),
                    confidence=round(score, 3),
                )
            )
        return boxes
    except Exception:
        return None


def _detect_with_opencv_haar(rgb: np.ndarray) -> List[FaceBox]:
    try:
        classifier_cls = getattr(cv2, "CascadeClassifier", None)
        if classifier_cls is None:
            # Fallback if cv2 namespace is corrupt in current process
            import cv2.gapi
            classifier_cls = cv2.CascadeClassifier
    except Exception:
        return []

    try:
        cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        cascade = classifier_cls(str(cascade_path))
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        raw_faces = cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(40, 40),
        )
        boxes: List[FaceBox] = []
        for (x, y, w, h) in raw_faces:
            boxes.append(
                FaceBox(
                    x=int(x),
                    y=int(y),
                    width=int(w),
                    height=int(h),
                    confidence=0.85,
                )
            )
        return boxes
    except Exception:
        return []


def detect_faces(image: Image.Image, min_confidence: float = 0.5) -> List[FaceBox]:
    rgb = np.array(image.convert("RGB"))
    mp_boxes = _detect_with_mediapipe_tasks(rgb, min_confidence=min_confidence)
    if mp_boxes is not None:
        return sorted(mp_boxes, key=lambda b: b.width * b.height, reverse=True)

    haar_boxes = _detect_with_opencv_haar(rgb)
    return sorted(haar_boxes, key=lambda b: b.width * b.height, reverse=True)


def analyze_face_framing(
    image: Image.Image,
    min_confidence: float = 0.5,
    edge_margin_ratio: float = 0.08,
) -> FaceAnalysisResult:
    """Detect faces and evaluate framing/edge proximity for portrait cropping."""
    img_w, img_h = image.size
    rgb = np.array(image.convert("RGB"))

    mp_boxes = _detect_with_mediapipe_tasks(rgb, min_confidence=min_confidence)
    if mp_boxes is not None:
        boxes = sorted(mp_boxes, key=lambda b: b.width * b.height, reverse=True)
        detector_used = "MediaPipe FaceDetector"
    else:
        boxes = sorted(_detect_with_opencv_haar(rgb), key=lambda b: b.width * b.height, reverse=True)
        detector_used = "OpenCV Haar Cascade"

    warnings: List[str] = []
    if not boxes:
        warnings.append("No face detected in the image.")
        return FaceAnalysisResult(
            faces=[],
            primary_face=None,
            warnings=warnings,
            guidance=(
                "Ensure the subject faces the camera directly with good lighting, "
                "or crop manually if needed."
            ),
            detector_used=detector_used,
        )

    if len(boxes) > 1:
        warnings.append(
            f"Multiple faces detected ({len(boxes)}). Using the largest detected "
            "face as the primary subject; verify the intended person is selected."
        )

    primary = boxes[0]
    margin_x = img_w * edge_margin_ratio
    margin_y = img_h * edge_margin_ratio

    near_edges: List[str] = []
    if primary.x < margin_x:
        near_edges.append("left")
    if primary.right > img_w - margin_x:
        near_edges.append("right")
    if primary.y < margin_y:
        near_edges.append("top")
    if primary.bottom > img_h - margin_y:
        near_edges.append("bottom")

    if near_edges:
        warnings.append(
            f"Detected face is close to the {', '.join(near_edges)} edge of the frame."
        )

    face_height_ratio = primary.height / max(1, img_h)
    if face_height_ratio < 0.18:
        guidance = "Face appears small in the frame; step closer or zoom in slightly before cropping."
    elif face_height_ratio > 0.75:
        guidance = "Face fills most of the frame height; ensure headroom and shoulders have enough space."
    elif near_edges:
        guidance = "Adjust framing or crop box so the face has comfortable breathing room from the edges."
    else:
        guidance = "Face position and scale look well-suited for centering and standard portrait framing."

    return FaceAnalysisResult(
        faces=boxes,
        primary_face=primary,
        warnings=warnings,
        guidance=guidance,
        detector_used=detector_used,
    )


def crop_to_target_aspect(
    image: Image.Image,
    target_aspect_ratio: float,
    face_box: Optional[FaceBox] = None,
    head_top_padding_ratio: float = 0.25,
    face_vertical_center_ratio: float = 0.45,
) -> Image.Image:
    """Crop an image to a target width/height ratio using face position if available."""
    if target_aspect_ratio <= 0:
        raise ValueError("target_aspect_ratio must be positive.")

    src = image.copy()
    img_w, img_h = src.size
    current_aspect = img_w / max(1, img_h)

    if current_aspect > target_aspect_ratio:
        crop_h = img_h
        crop_w = int(round(crop_h * target_aspect_ratio))
    else:
        crop_w = img_w
        crop_h = int(round(crop_w / target_aspect_ratio))

    crop_w = max(1, min(crop_w, img_w))
    crop_h = max(1, min(crop_h, img_h))

    if face_box is not None:
        face_cx, _ = face_box.center
        estimated_top = max(0.0, face_box.y - face_box.height * head_top_padding_ratio)
        estimated_bottom = min(float(img_h), float(face_box.bottom))
        subject_mid_y = (estimated_top + estimated_bottom) / 2.0

        desired_left = face_cx - (crop_w / 2.0)
        desired_top = subject_mid_y - (crop_h * face_vertical_center_ratio)
    else:
        desired_left = (img_w - crop_w) / 2.0
        desired_top = (img_h - crop_h) / 2.0

    left = int(round(max(0.0, min(desired_left, img_w - crop_w))))
    top = int(round(max(0.0, min(desired_top, img_h - crop_h))))
    right = left + crop_w
    bottom = top + crop_h

    return src.crop((left, top, right, bottom))
