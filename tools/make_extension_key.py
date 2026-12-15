"""Make a Chrome extension key pair. Run once. Keep key.pem private: never commit it."""
import base64
import hashlib
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
der_pub = key.public_key().public_bytes(
    serialization.Encoding.DER,
    serialization.PublicFormat.SubjectPublicKeyInfo,
)
ext_id = ''.join(chr(ord('a') + int(c, 16)) for c in hashlib.sha256(der_pub).hexdigest()[:32])
with open('key.pem', 'wb') as f:
    f.write(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
print('manifest key:', base64.b64encode(der_pub).decode())
print('extension ID:', ext_id)
