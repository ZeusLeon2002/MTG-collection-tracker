"""Serialize Qt layout state into the application's local preferences."""
from PySide6.QtCore import QByteArray

def encode_state(data: QByteArray) -> str:
    return bytes(data.toBase64().data()).decode('ascii')

def decode_state(value: str) -> QByteArray:
    return QByteArray.fromBase64(QByteArray(value.encode('ascii')))
