"""Abstract base interface for audio capture engines."""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Any


class BaseAudioCapture(ABC):
    """Abstract interface defining the audio recording contract."""

    @property
    @abstractmethod
    def is_recording(self) -> bool:
        """Whether audio capture is currently active."""
        pass

    @property
    @abstractmethod
    def captured_duration(self) -> float:
        """Total duration of recorded audio in seconds."""
        pass

    @abstractmethod
    def start(self) -> None:
        """Begin capturing meeting audio to the target output path."""
        pass

    @abstractmethod
    def stop(self) -> Path:
        """Stop capturing and return the finalized audio file path."""
        pass

    @abstractmethod
    def get_stats(self) -> Dict[str, Any]:
        """Return recording metadata and statistics."""
        pass
