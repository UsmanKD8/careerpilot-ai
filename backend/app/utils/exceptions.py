"""One error type for the whole API. Handlers in main.py turn it into {"error", "code"}."""


# Error with a clear message, code and HTTP status
class AppError(Exception):
    # Store the error message, code and status
    def __init__(self, message, code="BAD_REQUEST", status=400):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


# Create a 404 Not Found error
def not_found(what="Item"):
    return AppError(f"{what} not found.", "NOT_FOUND", 404)
