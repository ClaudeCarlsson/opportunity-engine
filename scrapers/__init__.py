"""Scraper registry with auto-discovery."""

from scrapers.base import BaseScraper, RawSignalData

_REGISTRY: dict[str, type[BaseScraper]] = {}


def register(name: str):
    """Decorator to register a scraper class."""
    def wrapper(cls):
        _REGISTRY[name] = cls
        return cls
    return wrapper


def get_scraper(name: str, **kwargs) -> BaseScraper:
    if name not in _REGISTRY:
        raise KeyError(f"Unknown scraper: {name}. Available: {list(_REGISTRY.keys())}")
    return _REGISTRY[name](**kwargs)


def list_scrapers() -> list[str]:
    return list(_REGISTRY.keys())


def get_all_scrapers(**kwargs) -> list[BaseScraper]:
    return [cls(**kwargs) for cls in _REGISTRY.values()]


# Auto-import all scraper modules to trigger registration
def _auto_discover():
    import importlib
    import pkgutil
    import scrapers as pkg
    for _importer, modname, _ispkg in pkgutil.iter_modules(pkg.__path__):
        if modname != "base":
            importlib.import_module(f"scrapers.{modname}")


_auto_discover()
