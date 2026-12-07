"""Girişli tarayıcı toplayıcıları. `BROWSER_COLLECTORS[type]` = `async collect(src, cfg)`."""

from app.jobs.collectors import indeed, jobgether, kariyernet, linkedin, youthall
from app.jobs.collectors.common import NeedsLogin, SourceBlocked

BROWSER_COLLECTORS = {
    "linkedin": linkedin.collect,
    "indeed": indeed.collect,
    "kariyernet": kariyernet.collect,
    "youthall": youthall.collect,
    "jobgether": jobgether.collect,
}

__all__ = ["BROWSER_COLLECTORS", "NeedsLogin", "SourceBlocked"]
