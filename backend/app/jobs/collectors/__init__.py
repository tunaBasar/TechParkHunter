"""Girişli tarayıcı toplayıcıları. `BROWSER_COLLECTORS[type]` = `async collect(src, cfg)`."""

from app.jobs.collectors import (
    anbeankampus, indeed, jobgether, kariyernet, linkedin, techcareer, toptalent, youthall,
)
from app.jobs.collectors.common import NeedsLogin, SourceBlocked

BROWSER_COLLECTORS = {
    "linkedin": linkedin.collect,
    "indeed": indeed.collect,
    "kariyernet": kariyernet.collect,
    "youthall": youthall.collect,
    "jobgether": jobgether.collect,
    "techcareer": techcareer.collect,
    "toptalent": toptalent.collect,
    "anbeankampus": anbeankampus.collect,
}

__all__ = ["BROWSER_COLLECTORS", "NeedsLogin", "SourceBlocked"]
