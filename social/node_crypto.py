import os

from cryptography.fernet import Fernet, InvalidToken


# AI Assistance
# Co-written with Claude (Anthropic, Claude Code) 2026-11-30
# Prompt: check node-to-node code against phase 3 user stories and fix interop problems
class NodeKeyError(ValueError):
    """NODE_ENCRYPTION_KEY is missing, invalid, or not the key a password was saved with."""


def get_cipher():
    key = os.environ.get("NODE_ENCRYPTION_KEY")

    if not key:
        raise NodeKeyError("NODE_ENCRYPTION_KEY is not configured.")

    try:
        return Fernet(key.encode("utf-8"))
    except ValueError as error:
        raise NodeKeyError("NODE_ENCRYPTION_KEY is not a valid key.") from error


def encrypt_password(password):
    return get_cipher().encrypt(
        password.encode("utf-8")
    ).decode("utf-8")


def decrypt_password(encrypted_password):
    try:
        return get_cipher().decrypt(
            encrypted_password.encode("utf-8")
        ).decode("utf-8")
    except InvalidToken as error:
        #the key changed after this password was saved
        raise NodeKeyError(
            "Saved node password cannot be read. Re-enter it in the admin."
        ) from error
