"""Safe public failures; do not expose raw upstream responses or credentials."""


class ImageGenerationError(RuntimeError):
    def __init__(
        self,
        message: str,
        code: str = "image_generation_failed",
        retryable: bool = True,
    ):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
