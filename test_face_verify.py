#!/usr/bin/env python
"""Test face verification functionality"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

import cv2
import base64
import numpy as np
from face_engine import FaceEngine
from database import get_all_drivers

# Suppress logging
import logging
logging.basicConfig(level=logging.CRITICAL)

print("=" * 60)
print("FACE VERIFICATION TEST")
print("=" * 60)

# Initialize face engine
fe = FaceEngine(tolerance=0.5)
print(f"FaceEngine created. Is mock: {fe.is_mock}")

# Load all drivers
drivers = get_all_drivers()
print(f"\nTotal drivers in DB: {len(drivers)}")
for d in drivers:
    face = "YES" if d.get('face_file') else "NO"
    print(f"  {d['license']}: {d['name']} - Face file: {face}")

# Load known faces
print("\nLoading known faces into engine...")
fe.load_known_faces(drivers)
print(f"Loaded drivers: {fe.loaded_drivers}")
print(f"Known faces count: {len(fe._known)}")

# Test with a driver that has a face
if len(fe._known) > 0:
    test_license = fe.loaded_drivers[0]
    print(f"\nTesting verification for: {test_license}")

    # Get driver's face file
    driver = next(d for d in drivers if d['license'] == test_license)
    face_file = driver['face_file']
    face_path = os.path.join('faces', face_file)

    if os.path.exists(face_path):
        # Read and encode the image
        with open(face_path, 'rb') as f:
            img_data = f.read()
        nparr = np.frombuffer(img_data, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is not None:
            # Convert to base64
            _, buf = cv2.imencode('.jpg', img)
            b64 = base64.b64encode(buf).decode('utf-8')
            b64_with_header = f'data:image/jpeg;base64,{b64}'

            # Test 1: Same image (should match)
            print("\nTest 1: Verify with SAME image (should match)")
            result = fe.verify_from_b64(test_license, b64_with_header)
            print(f"  matched: {result[0]}")
            print(f"  confidence: {result[1]}")
            print(f"  message: {result[2]}")

            # Test 2: Rotate image slightly (should fail)
            print("\nTest 2: Verify with rotated image (should fail or lower confidence)")
            (h, w) = img.shape[:2]
            center = (w // 2, h // 2)
            M = cv2.getRotationMatrix2D(center, 15, 1.0)
            rotated = cv2.warpAffine(img, M, (w, h))
            _, buf2 = cv2.imencode('.jpg', rotated)
            b64_rot = base64.b64encode(buf2).decode('utf-8')
            b64_rot_header = f'data:image/jpeg;base64,{b64_rot}'
            result2 = fe.verify_from_b64(test_license, b64_rot_header)
            print(f"  matched: {result2[0]}")
            print(f"  confidence: {result2[1]}")

            # Test 3: Different person (using the second driver if exists)
            if len(fe.loaded_drivers) > 1:
                other_license = [d for d in fe.loaded_drivers if d != test_license][0]
                print(f"\nTest 3: Verify {test_license}'s image against {other_license}'s template (should NOT match)")
                result3 = fe.verify_from_b64(other_license, b64_with_header)
                print(f"  matched: {result3[0]}")
                print(f"  confidence: {result3[1]}")
        else:
            print("ERROR: Could not decode image")
    else:
        print(f"ERROR: Face file not found: {face_path}")
else:
    print("ERROR: No faces loaded!")

print("\n" + "=" * 60)
print("Test complete")
print("=" * 60)
