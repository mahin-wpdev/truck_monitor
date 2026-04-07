import sqlite3
import hashlib
import binascii
import os

def hash_password(password: str, salt: bytes = None, iterations: int = 100000) -> str:
    if salt is None:
        salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return f'pbkdf2_sha256${iterations}${binascii.hexlify(salt).decode()}${binascii.hexlify(dk).decode()}'

# Set password to "admin123"
new_hash = hash_password('admin123')
print(f"New hash: {new_hash}")

# Update database
conn = sqlite3.connect('data/drivers.db')
cur = conn.cursor()
cur.execute("UPDATE config SET value = ? WHERE key = 'admin_password_hash'", (new_hash,))
if cur.rowcount == 0:
    # Insert if not exists
    cur.execute("INSERT INTO config (key, value) VALUES ('admin_password_hash', ?)", (new_hash,))
conn.commit()
conn.close()
print("Admin password updated to 'admin123'")
