class ApplicationError(Exception):
    pass


class ConfigUnavailable(ApplicationError):
    pass


class ConfigNotFound(ConfigUnavailable):
    """The config source holds no active config (e.g. no confirmed catalog configuration)."""


class InputsUnavailable(ApplicationError):
    pass


class ConfigInvalid(ApplicationError):
    def __init__(self, errors: tuple[str, ...]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


class InvalidRequest(ApplicationError):
    pass


class PoolNotFound(ApplicationError):
    pass
