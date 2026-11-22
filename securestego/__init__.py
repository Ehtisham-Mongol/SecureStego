"""SecureStego: AES-256-GCM encryption + LSB steganography for images and WAV audio."""
from .engine import capacity_info, extract, hide

__version__ = "1.0.0"
__all__ = ["hide", "extract", "capacity_info", "__version__"]
