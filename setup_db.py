"""
setup_db.py — প্রথমবার ডেটাবেজ ও ড্রাইভার সেটআপ
চালান: python setup_db.py
"""
import hashlib
import binascii
import os
import sys

# Ensure UTF-8 output on Windows
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')

sys.path.insert(0, os.path.dirname(__file__))
from database import init_db, add_driver, get_all_drivers, set_config


def hash_pin(pin: str) -> str:
    """Hash driver PIN using SHA256 (for backward compatibility)"""
    return hashlib.sha256(pin.encode()).hexdigest()


def hash_admin_password(password: str, iterations: int = 100000) -> str:
    """Hash admin password using PBKDF2-HMAC(SHA256) for better security"""
    salt = os.urandom(16)
    pwd_hash = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return f"pbkdf2_sha256${iterations}${binascii.hexlify(salt).decode()}${binascii.hexlify(pwd_hash).decode()}"


def setup():
    print("=" * 50)
    print("ট্রাক ড্রাইভার মনিটর — ডেটাবেজ সেটআপ")
    print("=" * 50)

    # ডেটাবেজ তৈরি
    init_db()

    # ডেমো ড্রাইভার তালিকা
    demo_drivers = [
        {
            "license":  "DL-1234-DHK",
            "name":     "রকিব হোসেন",
            "pin":      "1234",
            "vehicle":  "ঢাকা-মেট্রো-ট-১১-৭৭৪৩",
        },
        {
            "license":  "DL-5678-CTG",
            "name":     "সালাম মিয়া",
            "pin":      "5678",
            "vehicle":  "চট্টগ্রাম-ট-০৫-৩৩২১",
        },
        {
            "license":  "DL-9012-RJH",
            "name":     "করিম উদ্দিন",
            "pin":      "9012",
            "vehicle":  "রাজশাহী-ট-০৭-৮৮৯০",
        },
        {
            "license":  "DL-3456-SYL",
            "name":     "জামাল উদ্দিন",
            "pin":      "3456",
            "vehicle":  "সিলেট-ট-০৩-১১২২",
        },
    ]

    added = 0
    for d in demo_drivers:
        ok = add_driver(
            license_no=d["license"],
            name=d["name"],
            pin_hash=hash_pin(d["pin"]),
            vehicle=d["vehicle"],
            face_file=None,  # মুখের ছবি পরে অ্যাডমিন প্যানেল থেকে যোগ করুন
        )
        status = "✓ যোগ করা হয়েছে" if ok else "⚠ আগে থেকেই আছে"
        print(f"  {status}: {d['name']} ({d['license']}) — PIN: {d['pin']}")
        if ok:
            added += 1

    print(f"\n✓ {added} নতুন ড্রাইভার যোগ করা হয়েছে")

    # Generate a secure random admin password
    import secrets
    import string

    # Generate 16-character random password with letters, digits, and punctuation
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    default_admin_password = ''.join(secrets.choice(alphabet) for _ in range(16))
    admin_password_hash = hash_admin_password(default_admin_password)
    set_config('admin_password_hash', admin_password_hash)
    print(f"\n🔐 A secure random admin password has been generated:")
    print(f"   👉  {default_admin_password}")
    print("   ⚠️  Save this password! It will NOT be shown again.")
    print("   📝  Change it after first login via admin settings!")

    # faces ফোল্ডার
    faces_dir = os.path.join(os.path.dirname(__file__), "faces")
    os.makedirs(faces_dir, exist_ok=True)
    print(f"\n📁 মুখের ছবি রাখুন: {faces_dir}/")
    print("   ছবির নাম হবে লাইসেন্স নম্বর অনুযায়ী, যেমন: DL-1234-DHK.jpg")

    print("\n" + "=" * 50)
    print("এখন চালান: python main.py")
    print("তারপর ব্রাউজারে যান: http://localhost:5000")
    print("=" * 50)

    # বর্তমান ড্রাইভার তালিকা দেখান
    drivers = get_all_drivers()
    print(f"\nমোট নিবন্ধিত ড্রাইভার: {len(drivers)}")
    for d in drivers:
        face = "✓ ছবি আছে" if d["face_file"] else "✗ ছবি নেই"
        print(f"  [{d['license']}] {d['name']} — {d['vehicle']} — {face}")


if __name__ == "__main__":
    setup()
