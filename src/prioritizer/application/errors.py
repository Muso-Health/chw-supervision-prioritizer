class ApplicationError(Exception):
    pass


class ConfigUnavailable(ApplicationError):
    pass


class InputsUnavailable(ApplicationError):
    pass


class ConfigInvalid(ApplicationError):
    def __init__(self, errors: tuple[str, ...]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors
