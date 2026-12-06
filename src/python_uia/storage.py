from typing import TYPE_CHECKING

from .models import ErrorCode, UIAError

if TYPE_CHECKING:
    from cryptography.fernet import Fernet


def cipher(profile_id: str, *, create: bool) -> "Fernet":
    try:
        import keyring
        from cryptography.fernet import Fernet
    except ImportError as exc:
        raise UIAError(
            ErrorCode.STATE_UNAVAILABLE,
            "Install the persist extra to save or restore session state.",
        ) from exc

    service = "python-uia-profile-state"
    try:
        key = keyring.get_password(service, profile_id)
        if key is None and create:
            key = Fernet.generate_key().decode("ascii")
            keyring.set_password(service, profile_id, key)
        if key is not None:
            return Fernet(key.encode("ascii"))
    except (keyring.errors.KeyringError, ValueError, OSError) as exc:
        raise UIAError(
            ErrorCode.STATE_UNAVAILABLE, "The OS keyring could not unlock profile state."
        ) from exc
    raise UIAError(ErrorCode.STATE_UNAVAILABLE, "The profile key is unavailable in the OS keyring.")


def decrypt(profile_id: str, content: bytes) -> bytes:
    profile_cipher = cipher(profile_id, create=False)
    from cryptography.fernet import InvalidToken

    try:
        return profile_cipher.decrypt(content)
    except InvalidToken as exc:
        raise UIAError(
            ErrorCode.STATE_UNAVAILABLE, "Saved profile state cannot be decrypted."
        ) from exc
