from typing import Optional


class VoiceError(Exception):
    """Erreur typée de base pour le module Live Voice."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: int = 400,
        ws_close_code: int = 1008,
        detail: Optional[str] = None,
    ):
        self.code = code
        self.message = message
        self.http_status = http_status
        self.ws_close_code = ws_close_code
        self.detail = detail
        super().__init__(message)


class VoiceAuthError(VoiceError):
    """Erreur d'authentification ou d'autorisation WebSocket."""

    def __init__(
        self,
        message: str = "Authentification WebSocket requise ou invalide.",
        *,
        code: str = "VOICE_AUTH_INVALID",
        http_status: int = 401,
        ws_close_code: int = 1008,
    ):
        super().__init__(
            code=code,
            message=message,
            http_status=http_status,
            ws_close_code=ws_close_code,
        )


class VoiceSessionConflictError(VoiceError):
    """Refus d'ouverture : une session vocale active existe déjà pour l'utilisateur."""

    def __init__(self, message: str = "Une session Live Voice est déjà active pour ce compte."):
        super().__init__(
            code="VOICE_SESSION_ACTIVE",
            message=message,
            http_status=409,
            ws_close_code=4409,
        )


class VoiceSessionNotFoundError(VoiceError):
    """Session vocale introuvable ou déjà terminée."""

    def __init__(self, message: str = "Session vocale introuvable ou terminée."):
        super().__init__(
            code="VOICE_SESSION_NOT_FOUND",
            message=message,
            http_status=404,
            ws_close_code=4404,
        )


class VoiceQuotaExceededError(VoiceError):
    """Quota vocal journalier épuisé ou durée maximale atteinte."""

    def __init__(
        self,
        message: str = "Quota vocal journalier atteint.",
        *,
        code: str = "VOICE_QUOTA_EXCEEDED",
    ):
        super().__init__(
            code=code,
            message=message,
            http_status=429,
            ws_close_code=4429,
        )


class VoiceProtocolError(VoiceError):
    """Message WebSocket malformé ou type non supporté."""

    def __init__(
        self,
        message: str = "Message de protocole vocal invalide.",
        *,
        code: str = "VOICE_PROTOCOL_ERROR",
    ):
        super().__init__(
            code=code,
            message=message,
            http_status=400,
            ws_close_code=1003,
        )


class VoiceProviderUnavailableError(VoiceError):
    """Aucun fournisseur Live Voice réel connecté dans cette phase."""

    def __init__(
        self,
        message: str = "Fournisseur vocal Live non encore connecté dans cette phase.",
    ):
        super().__init__(
            code="VOICE_PROVIDER_NOT_CONNECTED",
            message=message,
            http_status=503,
            ws_close_code=1013,
        )
