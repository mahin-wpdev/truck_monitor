"""
face_engine.py — মুখ শনাক্তকরণ ইঞ্জিন
OpenCV + face_recognition লাইব্রেরি
"""
import os
import cv2
import logging
import base64
import numpy as np
from datetime import datetime

# Import cv2 error if available
try:
    from cv2 import error as cv2_error
except ImportError:
    cv2_error = Exception

logger = logging.getLogger(__name__)

FACES_DIR = os.path.join(os.path.dirname(__file__), "faces")


def _load_face_recognition():
    """face_recognition লাইব্রেরি লোড করুন (না থাকলে mock)"""
    try:
        import face_recognition
        return face_recognition
    except ImportError:
        logger.warning("[Face] face_recognition ইনস্টল নেই — Mock mode")
        return None


class FaceEngine:
    def __init__(self, tolerance=0.5):
        self.tolerance = tolerance          # মুখ মেলানোর সীমা (কম = কড়া)
        self._fr = _load_face_recognition()
        self._known = {}                    # {license: encoding}
        self._cap = None
        os.makedirs(FACES_DIR, exist_ok=True)

    # ── Encoding ───────────────────────────────────────────────────

    def load_known_faces(self, drivers: list):
        """ডেটাবেজের ড্রাইভার তালিকা থেকে মুখ লোড করুন"""
        self._known.clear()
        if not self._fr:
            return

        for d in drivers:
            face_file = d.get("face_file")
            if not face_file:
                continue
            path = os.path.join(FACES_DIR, face_file)
            if not os.path.exists(path):
                logger.warning(f"[Face] ছবি নেই: {path}")
                continue
            try:
                img = self._fr.load_image_file(path)
                encs = self._fr.face_encodings(img)
                if encs:
                    self._known[d["license"].upper()] = encs[0]
                    logger.info(f"[Face] লোড: {d['name']} ({d['license']})")
            except Exception as e:
                logger.error(f"[Face] লোড ব্যর্থ {d['license']}: {e}")

    def encode_image_file(self, image_path):
        """একটি ছবি ফাইল থেকে encoding বের করুন"""
        if not self._fr:
            return None
        try:
            img = self._fr.load_image_file(image_path)
            encs = self._fr.face_encodings(img)
            return encs[0] if encs else None
        except Exception as e:
            logger.error(f"[Face] Encoding ব্যর্থ: {e}")
            return None

    def save_driver_face(self, license_no, image_data_b64):
        """
        Base64 ইমেজ থেকে ড্রাইভারের মুখ সংরক্ষণ করুন।
        Returns: (filename, success, message)
        """
        filename = f"{license_no.upper()}.jpg"
        filepath = os.path.join(FACES_DIR, filename)
        try:
            # Limit image size to prevent DoS (max 10MB)
            MAX_IMAGE_SIZE = 10 * 1024 * 1024
            parts = image_data_b64.split(",")
            if len(parts) < 2:
                return None, False, "ভুল ইমেজ ফরম্যাট"
            img_data = parts[-1]
            if not img_data or len(img_data) == 0:
                return None, False, "ইমেজ ডেটা খালি"
            if len(img_data) > MAX_IMAGE_SIZE:
                return None, False, "ইমেজ খুব বড় (সর্বোচ্চ 10MB)"

            img_bytes = base64.b64decode(img_data)
            if not img_bytes or len(img_bytes) == 0:
                return None, False, "ইমেজ ডিকোড করা যায়নি (খালি ডেটা)"

            nparr = np.frombuffer(img_bytes, np.uint8)
            if nparr.size == 0:
                return None, False, "ইমেজ বাফরে খালি"

            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if img is None:
                return None, False, "ইমেজ ডিকোড করা যায়নি (ভালো ছবি না)"

            # OpenCV BGR → RGB
            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

            if self._fr:
                encs = self._fr.face_encodings(img_rgb)
                if not encs:
                    return None, False, "ছবিতে কোনো মুখ পাওয়া যায়নি"

            cv2.imwrite(filepath, img)
            logger.info(f"[Face] সংরক্ষিত: {filepath}")
            return filename, True, "মুখ সফলভাবে নিবন্ধিত হয়েছে"
        except Exception as e:
            logger.error(f"[Face] সংরক্ষণ ব্যর্থ: {e}")
            return None, False, str(e)

    # ── Verification ───────────────────────────────────────────────

    def verify_from_b64(self, license_no, image_b64):
        """
        Base64 ইমেজ থেকে মুখ যাচাই করুন।
        Returns: (matched: bool, confidence: float, message: str)
        """
        # Mock mode: সবসময় পাস
        if not self._fr:
            return True, 0.95, "Mock mode — যাচাই সফল (হার্ডওয়্যার ছাড়া)"

        license_no = license_no.upper()
        known_enc = self._known.get(license_no)

        if known_enc is None:
            return False, 0.0, f"লাইসেন্স {license_no}-এর কোনো নিবন্ধিত মুখ নেই"

        try:
            # Limit image size to prevent DoS (max 10MB)
            MAX_IMAGE_SIZE = 10 * 1024 * 1024
            img_data = image_b64.split(",")[-1]
            if len(img_data) > MAX_IMAGE_SIZE:
                return False, 0.0, "ইমেজ খুব বড় (সর্বোচ্চ 10MB)"

            img_bytes = base64.b64decode(img_data)

            # Check if bytes are empty
            if not img_bytes or len(img_bytes) == 0:
                return False, 0.0, "ইমেজ ডেটা খালি (empty)"

            nparr = np.frombuffer(img_bytes, np.uint8)

            # Check if numpy array is empty before imdecode
            if nparr.size == 0:
                return False, 0.0, "ইমেজ বাফার খালি"

            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            if img is None or img.size == 0:
                return False, 0.0, "ইমেজ ডিকোড করা যায়নি (ভালো ছবি না)"

            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            face_locs = self._fr.face_locations(img_rgb, model="hog")
            if not face_locs:
                return False, 0.0, "ক্যামেরায় কোনো মুখ পাওয়া যায়নি"

            # Security: reject if multiple faces detected (could be impersonation)
            if len(face_locs) > 1:
                return False, 0.0, f"ছবিতে {len(face_locs)}টি মুখ পাওয়া গেছে — শুধু ஒক mặt ব্যবহার করুন"

            unknown_encs = self._fr.face_encodings(img_rgb, face_locs)
            if not unknown_encs:
                return False, 0.0, "মুখের বৈশিষ্ট্য বিশ্লেষণ ব্যর্থ"

            distances = self._fr.face_distance([known_enc], unknown_encs[0])
            dist = float(distances[0])
            confidence = round(1.0 - dist, 3)
            matched = dist <= self.tolerance

            if matched:
                return True, confidence, f"মুখ যাচাই সফল (নির্ভরযোগ্যতা: {confidence:.0%})"
            else:
                return False, confidence, f"মুখ মেলেনি (দূরত্ব: {dist:.3f})"

        except cv2_error as e:
            logger.error(f"[Face] OpenCV ত্রুটি: {e}")
            return False, 0.0, "ছবি প্রসেসিং ত্রুটি (OpenCV)"
        except Exception as e:
            logger.error(f"[Face] যাচাই ব্যর্থ: {e}")
            return False, 0.0, f"যাচাই ত্রুটি: {str(e)}"

    def capture_frame_b64(self):
        """
        ওয়েবক্যাম থেকে একটি ফ্রেম ক্যাপচার করুন।
        Returns: base64 JPEG string বা None
        """
        try:
            cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                logger.warning("[Face] ক্যামেরা ওপেন করা যায়নি")
                return None
            ret, frame = cap.read()
            cap.release()
            if not ret or frame is None or frame.size == 0:
                logger.warning("[Face] ক্যামেরা থেকে ফ্রেম পাওয়া যায়নি")
                return None
            _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if buf is None or buf.size == 0:
                logger.warning("[Face] JPEG এনকোড ব্যর্থ")
                return None
            b64 = base64.b64encode(buf).decode("utf-8")
            return f"data:image/jpeg;base64,{b64}"
        except Exception as e:
            logger.error(f"[Face] ক্যামেরা ব্যর্থ: {e}")
            return None

    def detect_face_in_b64(self, image_b64):
        """ছবিতে মুখ আছে কিনা যাচাই করুন"""
        if not self._fr:
            return True, 1

        try:
            img_bytes = base64.b64decode(image_b64.split(",")[-1])
            nparr = np.frombuffer(img_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            locs = self._fr.face_locations(img_rgb, model="hog")
            return len(locs) > 0, len(locs)
        except Exception as e:
            logger.error(f"[Face] detect_face_in_b64 failed: {e}")
            return False, 0

    @property
    def loaded_drivers(self):
        return list(self._known.keys())

    @property
    def is_mock(self):
        return self._fr is None
