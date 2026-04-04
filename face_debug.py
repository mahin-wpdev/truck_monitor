#!/usr/bin/env python
"""Debug face verification in the login flow"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from main import app, face_engine
from database import get_all_drivers
import base64, cv2

print("=== FACE VERIFICATION DEBUG ===\n")

# 1. Check initial state
drivers = get_all_drivers()
print(f"Total drivers: {len(drivers)}")
print(f"Face engine loaded drivers: {face_engine.loaded_drivers}")
print(f"Face engine _known keys: {list(face_engine._known.keys())}\n")

# 2. Pick driver with face
driver = None
for d in drivers:
    if d.get('face_file'):
        driver = d
        break
if not driver:
    print("ERROR: No driver with face file found")
    sys.exit(1)

print(f"Using driver: {driver['license']} - {driver['name']}")
print(f"Face file: {driver['face_file']}\n")

# 3. Simulate the login flow: license verify, then load face, then PIN, then face verify
print("Step 1: Verify license (via API would work, we already have driver)")
print("Step 2: Load this single driver's face (as done in /api/login)")

# This is what main.py does at login:
face_engine.load_known_faces([driver])
print(f"After load_known_faces, _known has: {list(face_engine._known.keys())}")
print(f"Driver license in _known: {driver['license'] in face_engine._known}\n")

# 4. Prepare face image from file
face_path = os.path.join('faces', driver['face_file'])
if not os.path.exists(face_path):
    print(f"ERROR: Face file missing: {face_path}")
    sys.exit(1)

img = cv2.imread(face_path)
if img is None:
    print(f"ERROR: Could not read image")
    sys.exit(1)

_, buf = cv2.imencode('.jpg', img)
b64 = base64.b64encode(buf).decode('utf-8')
image_b64 = f'data:image/jpeg;base64,{b64}'

# 5. Test verification directly
print("Step 3: Verify face (call verify_from_b64 directly)")
matched, confidence, message = face_engine.verify_from_b64(driver['license'], image_b64)
print(f"Result: matched={matched}, confidence={confidence}")
print(f"Message: {message}\n")

# 6. Test via Flask test client
print("Step 4: Test via Flask /api/verify/face endpoint")
client = app.test_client()
resp = client.post('/api/verify/face', json={'license': driver['license'], 'image': image_b64})
print(f"Response status: {resp.status_code}")
print(f"Response JSON: {resp.get_json()}\n")

print("=== END ===")
