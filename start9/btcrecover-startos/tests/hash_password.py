"""Prints UI_PASSWORD_HASH for a password, like startos/utils.ts does."""

import hashlib
import os
import sys

salt = os.urandom(16)
key = hashlib.scrypt(sys.argv[1].encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
print(f"scrypt:16384:8:1:{salt.hex()}:{key.hex()}")
