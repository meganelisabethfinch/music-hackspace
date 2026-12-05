"""Player analysis: what the player sounds like, and who they should jam with next.

The heavy dependencies (torch, Basic Pitch, CLAP, librosa) are imported only when analyse_take runs,
so the rest of the app works without requirements-analysis.txt installed.
"""

from .analyse import MODES, AnalysisError, analyse_take, warm_up

__all__ = ["analyse_take", "warm_up", "AnalysisError", "MODES"]
