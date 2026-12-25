class PostingError(Exception):
    """The request cannot be carried out. `status_code` is the HTTP answer."""

    status_code = 409


class NotFoundError(PostingError):
    status_code = 404


class InvalidChoiceError(PostingError):
    status_code = 400


class AlreadyPostedError(PostingError):
    pass


class StaleSuggestionError(PostingError):
    pass


class AlreadyReversedError(PostingError):
    pass


class ConflictError(PostingError):
    pass
