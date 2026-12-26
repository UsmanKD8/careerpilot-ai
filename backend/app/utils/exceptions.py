"""One error type for the whole API. Handlers in main.py turn it into {"error", "code"}."""


class AppError(Exception):
    def __init__(self, message, code="BAD_REQUEST", status=400):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


def not_found(what="Item"):
    return AppError(f"{what} not found.", "NOT_FOUND", 404)
