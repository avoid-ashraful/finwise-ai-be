FETCHERS = {}


def get_fetcher(method: str):
    return FETCHERS[method]
