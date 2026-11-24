"""Abstract base interface for meeting summarization engines."""
from abc import ABC, abstractmethod
from typing import List, Tuple
from pathlib import Path


class BaseSummarizationService(ABC):
    """Abstract interface defining the meeting summarization and notes contract."""

    @abstractmethod
    def check_health(self) -> bool:
        """Check if the LLM backend is available and responsive."""
        pass

    @abstractmethod
    def list_models(self) -> List[str]:
        """List available models in the LLM backend."""
        pass

    @abstractmethod
    def generate_notes(self, transcript: str) -> str:
        """Generate structured meeting notes with key topics and action items."""
        pass

    @abstractmethod
    def generate_summary(self, transcript: str) -> str:
        """Generate an executive summary of the meeting."""
        pass

    @abstractmethod
    def save_notes_and_summary(
        self,
        notes_content: str,
        summary_content: str,
        notes_dir: Path,
        summary_dir: Path,
    ) -> Tuple[Path, Path]:
        """Save generated notes and summary artifacts to disk."""
        pass
