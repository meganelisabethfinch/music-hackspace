"""Player analysis: what the player sounds like, and who they should jam with next.

The heavy dependencies (torch, Basic Pitch, CLAP, librosa) are imported only when analyse_take runs,
so the rest of the app works without the analysis packages (requirements.txt) installed.
"""

from .analyse import MODES, AnalysisError, analyse_take, parse_key, start_warm_up, warm_up

__all__ = ["analyse_take", "parse_key", "warm_up", "start_warm_up", "AnalysisError", "MODES"]
