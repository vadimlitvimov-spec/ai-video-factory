"""Use only modules from this checkout when pytest collects the core tests."""
from pathlib import Path
import sys

SERVICES = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(path) for path in (
    SERVICES / 'core/app',
    SERVICES / 'core/scripts',
    SERVICES / 'broll-engine/tools',
    SERVICES / 'network-orchestrator',
)]
