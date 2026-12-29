import ctypes
from ctypes import wintypes

class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ('cbData', wintypes.DWORD),
        ('pbData', ctypes.POINTER(ctypes.c_byte))
    ]

CryptProtectData = ctypes.windll.crypt32.CryptProtectData
CryptUnprotectData = ctypes.windll.crypt32.CryptUnprotectData
LocalFree = ctypes.windll.kernel32.LocalFree

CRYPTPROTECT_UI_FORBIDDEN = 0x01

def encrypt_string(plaintext: str) -> bytes:
    if not plaintext:
        return b""

    data_bytes = plaintext.encode('utf-8')
    data_in = DATA_BLOB(
        len(data_bytes),
        ctypes.cast(ctypes.create_string_buffer(data_bytes), ctypes.POINTER(ctypes.c_byte))
    )
    data_out = DATA_BLOB()

    success = CryptProtectData(
        ctypes.byref(data_in),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(data_out)
    )

    if not success:
        raise ctypes.WinError()

    encrypted_bytes = ctypes.string_at(data_out.pbData, data_out.cbData)
    LocalFree(data_out.pbData)
    return encrypted_bytes

def decrypt_string(encrypted_bytes: bytes) -> str:
    if not encrypted_bytes:
        return ""

    data_in = DATA_BLOB(
        len(encrypted_bytes),
        ctypes.cast(ctypes.create_string_buffer(encrypted_bytes), ctypes.POINTER(ctypes.c_byte))
    )
    data_out = DATA_BLOB()

    success = CryptUnprotectData(
        ctypes.byref(data_in),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(data_out)
    )

    if not success:
        raise ctypes.WinError()

    decrypted_bytes = ctypes.string_at(data_out.pbData, data_out.cbData)
    LocalFree(data_out.pbData)
    return decrypted_bytes.decode('utf-8')
