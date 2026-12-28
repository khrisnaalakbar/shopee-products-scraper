"""Exceptions used across the scraper."""


class CurlError(Exception):
    pass


class LinkError(Exception):
    pass


class SessionExpired(Exception):
    pass


class ScrapeError(Exception):
    pass