"""Transformadores por colección: documento de Mongo → filas de las tablas relacionales."""

from . import affiliations, events, patents, person, projects, sources, subjects, works
from .common import Emitter

MODULES = {"works": works, "person": person, "affiliations": affiliations, "sources": sources,
           "subjects": subjects, "projects": projects, "patents": patents, "events": events}

__all__ = ["Emitter", "MODULES"]
