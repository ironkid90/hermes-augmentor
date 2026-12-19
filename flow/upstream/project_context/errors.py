class Denied(Exception):
    """Only constant public codes belong here."""


def require(test, code='invalid_request'):
    if not test:
        raise Denied(code)


