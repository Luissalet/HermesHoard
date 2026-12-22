"""The travel notebook (Cuaderno): what the person leaves from the phone while travelling and the pages made of it.

It keeps its own folder (``<data>/journal``) and works with every module off, because losing a photo is worse than not
knowing which trip it belongs to. With the trips module on, a day also knows its bookings.
"""
from .service import install
from .tools import NAMES, TOOLS, call

__all__ = ["install", "NAMES", "TOOLS", "call"]
