class DomainError(Exception):
    pass


class InvalidConfig(DomainError):
    def __init__(self, errors: tuple[str, ...]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors
