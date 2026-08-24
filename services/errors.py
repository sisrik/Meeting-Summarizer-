class AppError(Exception):
    def __init__(self, message, status_code=400, code="request_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class ConfigurationError(AppError):
    def __init__(self, message):
        super().__init__(message, status_code=503, code="configuration_error")


class TranscriptionError(AppError):
    def __init__(self, message, status_code=502):
        super().__init__(message, status_code=status_code, code="transcription_error")


class AnalysisError(AppError):
    def __init__(self, message, status_code=502):
        super().__init__(message, status_code=status_code, code="analysis_error")
