import io
import os
import uuid
import random
import string
import qrcode
import werkzeug.security as security
from itsdangerous import URLSafeSerializer, BadSignature
from config import Config

CATEGORY_DEFAULT_IMAGES = {
    "Personal Care": "https://images.unsplash.com/photo-1556228720-195a672e8a03?auto=format&fit=crop&w=600&q=80",
    "Food & Beverage": "https://images.unsplash.com/photo-1556679343-c7306c1976bc?auto=format&fit=crop&w=600&q=80",
    "Electronics": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=600&q=80",
    "Footwear": "https://images.unsplash.com/photo-1542291026-7eec264c27ff?auto=format&fit=crop&w=600&q=80",
    "Cosmetics": "https://images.unsplash.com/photo-1620916566398-39f1143ab7be?auto=format&fit=crop&w=600&q=80",
    "Pharmaceuticals": "https://images.unsplash.com/photo-1584308666744-24d5c474f2ae?auto=format&fit=crop&w=600&q=80",
    "Apparel": "https://images.unsplash.com/photo-1523381210434-271e8be1f52b?auto=format&fit=crop&w=600&q=80",
    "Lifestyle": "https://images.unsplash.com/photo-1602143407151-7111542de6e8?auto=format&fit=crop&w=600&q=80",
    "Healthcare": "https://images.unsplash.com/photo-1611073615830-9f76902c10fe?auto=format&fit=crop&w=600&q=80",
}
FALLBACK_PRODUCT_IMAGE = "https://images.unsplash.com/photo-1586528116311-ad8dd3c8310d?auto=format&fit=crop&w=600&q=80"


def get_default_product_image(category):
    """Returns a distinct default product image URL for the given category."""
    return CATEGORY_DEFAULT_IMAGES.get(category, FALLBACK_PRODUCT_IMAGE)


def _get_serializer():
    return URLSafeSerializer(Config.SECRET_KEY, salt="authentix-qr-v1")


def sign_product_token(product_data):
    """Creates a compact signed token containing public info + code hash (never plaintext code)."""
    payload = {
        "id": product_data["product_id"],
        "n": product_data["product_name"],
        "b": product_data["brand"],
        "c": product_data["category"],
        "m": product_data.get("manufacturer", ""),
        "bn": product_data["batch_number"],
        "img": product_data.get("image_url", ""),
        "r": product_data["qr_reference"],
        "h": product_data["verification_code_hash"],
        "s": product_data.get("status", "Active"),
    }
    return _get_serializer().dumps(payload)


def verify_product_token(token, expected_ref=None):
    """Verifies signed product token and returns reconstructed product dict or None."""
    if not token:
        return None
    try:
        data = _get_serializer().loads(token)
        if expected_ref and data.get("r") != expected_ref:
            return None
        return {
            "product_id": data["id"],
            "product_name": data["n"],
            "brand": data["b"],
            "category": data["c"],
            "manufacturer": data.get("m", ""),
            "batch_number": data["bn"],
            "manufacturing_date": "",
            "expiry_date": "",
            "description": "",
            "image_url": data.get("img") or get_default_product_image(data["c"]),
            "qr_reference": data["r"],
            "verification_code_hash": data["h"],
            "status": data.get("s", "Active"),
        }
    except (BadSignature, KeyError, TypeError):
        return None


def generate_product_id():
    """Generates unique product ID like AUTH-2026-XXXXX"""
    rand_suffix = ''.join(random.choices(string.digits, k=5))
    return f"AUTH-2026-{rand_suffix}"


def generate_verification_code():
    """Generates random 12-char formatted verification code like X7K9-P4M2-Q8T6"""
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # Exclude confusing O, 0, I, 1
    p1 = ''.join(random.choices(chars, k=4))
    p2 = ''.join(random.choices(chars, k=4))
    p3 = ''.join(random.choices(chars, k=4))
    return f"{p1}-{p2}-{p3}"


def generate_qr_reference():
    """Generates unique QR reference token"""
    return f"ref-{uuid.uuid4().hex[:16]}"


def hash_verification_code(code):
    """Hashes verification code using werkzeug/pbkdf2 security"""
    normalized = code.strip().upper()
    return security.generate_password_hash(normalized, method='pbkdf2:sha256')


def verify_code_hash(submitted_code, stored_hash):
    """Secure comparison of submitted verification code with stored hash"""
    if not submitted_code or not stored_hash:
        return False
    normalized = submitted_code.strip().upper()
    try:
        return security.check_password_hash(stored_hash, normalized)
    except Exception as e:
        print(f"Hash check error: {e}")
        return False


def build_verify_url(qr_reference, domain_url="http://localhost:5000", signed_token=None):
    """Builds the verification URL encoded inside the QR code."""
    base = f"{domain_url.rstrip('/')}/verify?t={qr_reference}"
    if signed_token:
        return f"{base}&d={signed_token}"
    return base


def generate_qr_bytes(verify_url):
    """Generates QR code PNG image in memory and returns a BytesIO buffer."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(verify_url)
    qr.make(fit=True)

    img = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF").convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return buf


def generate_qr_image(qr_reference, domain_url="http://localhost:5000", signed_token=None):
    """
    Generates QR code PNG image encoding ONLY the verification URL (and optional signed metadata token).
    CRITICAL: Verification Code is NEVER encoded in the QR.
    """
    os.makedirs(Config.QR_FOLDER, exist_ok=True)
    verify_url = build_verify_url(qr_reference, domain_url=domain_url, signed_token=signed_token)

    buf = generate_qr_bytes(verify_url)
    filename = f"{qr_reference}.png"
    filepath = os.path.join(Config.QR_FOLDER, filename)
    with open(filepath, 'wb') as f:
        f.write(buf.getvalue())

    qr_url = f"/static/qrcodes/{filename}"
    if signed_token:
        qr_url = f"{qr_url}?d={signed_token}"
    return qr_url, verify_url
