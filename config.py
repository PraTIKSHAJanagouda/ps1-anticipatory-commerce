"""Tunable configuration for the Anticipatory Commerce agent."""
import os


class AgentConfig:
    """Configuration parameters controlling search budget, commit policy, and Rezolve integration."""

    # Maximum counted searches allowed per request (including final verification if needed).
    MAX_SEARCHES_PER_REQUEST: int = int(os.environ.get("MAX_SEARCHES_PER_REQUEST", "3"))

    # Minimum overall confidence required before committing early to a product.
    COMMIT_THRESHOLD: float = float(os.environ.get("COMMIT_THRESHOLD", "0.78"))

    # Minimum category confidence required before running an early search.
    MIN_CATEGORY_CONF: float = float(os.environ.get("MIN_CATEGORY_CONF", "0.75"))

    # Number of words to wait after a filter update before firing an early commit search.
    # Catches immediate self-corrections like "size M, oops, XS" or "black oops, grey".
    STABILIZE_WORDS: int = int(os.environ.get("STABILIZE_WORDS", "1"))

    # Extra words to wait after sentence/clause punctuation ('.', ',', '?') on the latest token.
    PUNCT_WAIT_WORDS: int = int(os.environ.get("PUNCT_WAIT_WORDS", "2"))

    # Rezolve Labs integration mode:
    # - "auto": use Rezolve Semantic Product Search when REZOLVE_API_KEY and REZOLVE_KB_ID are set,
    #           falling back to local tools.search on error or missing config.
    # - "semantic_early": use Rezolve for early/ambiguous searches, local search otherwise.
    # - "off": force local tools.search only.
    REZOLVE_MODE: str = os.environ.get("REZOLVE_MODE", "auto")

    # Network timeout (seconds) for Rezolve API calls.
    REZOLVE_TIMEOUT: float = float(os.environ.get("REZOLVE_TIMEOUT", "4.0"))
