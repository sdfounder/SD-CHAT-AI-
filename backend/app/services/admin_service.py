import os
import uuid
import time
import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.security import create_admin_access_token, invalidate_user_profile_cache
from app.database.connection import db_manager
from app.schemas.admin_schemas import (
    AdminStatsResponse,
    AdminUserItem,
    AdminUsersListResponse,
    AdminSubscriptionItem,
    AiProviderConfig,
    QuotaSettings,
    SystemErrorLogItem,
    AdminAuditLogItem,
    AnalyticsSummary,
    AnalyticsTimeSeriesPoint,
    TierAnalyticsItem,
    QuotaAnalytics,
    ErrorAnalyticsItem,
    ErrorAnalytics,
    PerformanceAnalytics,
    ConversationsAndAttachmentsAnalytics,
    ProviderAnalyticsItem,
    AdminAnalyticsResponse,
    AdminFeedbackItem,
    AdminFeedbackListResponse,
    AdminAlertItem,
    AdminAlertsResponse,
    SystemSettingsResponse,
    AiObservabilityThresholds,
    AdminTeamMemberItem,
    AdminTeamListResponse,
    AssignRoleRequest,
    AssignRoleResponse,
    ExceptionalConversationAccessRequest,
    ExceptionalConversationAccessResponse,
)


logger = logging.getLogger(__name__)

# Quotas globaux modifiables en mémoire / runtime
_runtime_quota_settings = {
    "free_messages_limit": 20,
    "free_attachments_limit": 3,
    "premium_messages_limit": 500,
    "premium_attachments_limit": 50,
    "max_attachment_size_mb": 10,
}

_stats_cache = {"data": None, "timestamp": 0.0}


class AdminService:
    """
    Service central de supervision et d'administration pour SD CHAT AI.
    - Toutes les opérations vérifient et tracent les droits administrateur.
    - Connexion directe et sécurisée sur Supabase (SD-DEV).
    """

    @staticmethod
    def _read_admin_secret_file() -> Dict[str, str]:
        """Lit les informations d'administration officielles depuis .sd_admin_secret.txt si présent."""
        path = "/home/sekoudiaby433/.sd_admin_secret.txt"
        creds = {
            "email": os.getenv("SD_ADMIN_EMAIL", ""),
            "password": os.getenv("SD_ADMIN_PASSWORD", ""),
            "uid": os.getenv("SD_ADMIN_UID", ""),
        }
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for line in f:
                        if "=" in line:
                            k, v = line.strip().split("=", 1)
                            if k == "EMAIL":
                                creds["email"] = v
                            elif k == "PASSWORD":
                                creds["password"] = v
                            elif k == "UID":
                                creds["uid"] = v
            except Exception as e:
                logger.warning("Lecture .sd_admin_secret.txt impossible: %s", e)
        return creds

    @staticmethod
    def get_admin_status() -> Dict[str, Any]:
        """Vérifie si un compte administrateur officiel est déjà configuré."""
        with db_manager.connect() as conn:
            rows = conn.run(
                """
                SELECT c.id, c.email, p.full_name, c.created_at
                FROM public.admin_credentials c
                LEFT JOIN public.profiles p ON p.id = c.id
                ORDER BY c.created_at ASC
                LIMIT 1
                """
            )
        if rows:
            email_val = rows[0][1] or ""
            masked = None
            if "@" in email_val:
                parts = email_val.split("@")
                masked = f"{parts[0][:3]}...@{parts[1]}"
            return {
                "has_admin": True,
                "registration_open": False,
                "admin_email_masked": masked,
                "admin_name": rows[0][2] or "Super Admin",
            }
        else:
            return {
                "has_admin": False,
                "registration_open": True,
                "admin_email_masked": None,
                "admin_name": None,
            }

    @staticmethod
    def register_first_admin(
        email: str,
        password: str,
        full_name: Optional[str] = None,
        user_id: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Inscrit le tout premier administrateur officiel (Email / Mot de passe).
        Règle stricte :
        - Concurrence protégée par pg_advisory_xact_lock.
        - Si un administrateur est déjà enregistré, l'inscription est définitivement fermée (HTTP 403).
        - Le mot de passe est haché via pgcrypto bcrypt dans public.admin_credentials.
        - Le rôle 'admin' et le statut 'premium' sont attribués côté serveur dans public.profiles.
        """
        clean_email = email.strip().lower()
        if not clean_email or "@" not in clean_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Adresse email invalide.",
            )

        if len(password.strip()) < 6:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le mot de passe doit comporter au moins 6 caractères.",
            )

        effective_name = full_name.strip() if full_name and full_name.strip() else "Super Admin"

        with db_manager.connect() as conn:
            conn.run("SELECT pg_advisory_xact_lock(9331429)")
            # 1. Vérifier si un administrateur officiel existe déjà dans admin_credentials
            existing = conn.run("SELECT COUNT(*) FROM public.admin_credentials")
            if existing and existing[0][0] > 0:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Un compte administrateur a déjà été initialisé. L'inscription est définitivement fermée.",
                )

            # 3. Récupérer l'ID existant ou en générer un nouveau
            existing_prof = conn.run(
                "SELECT id, full_name FROM public.profiles WHERE LOWER(email) = :email",
                email=clean_email,
            )
            if existing_prof:
                effective_uid = str(existing_prof[0][0])
                if not full_name and existing_prof[0][1]:
                    effective_name = existing_prof[0][1]
            else:
                effective_uid = user_id or str(uuid.uuid4())

            # 4. Enregistrer / promouvoir dans public.profiles avec rôle 'admin' et tier 'premium'
            conn.run(
                """
                INSERT INTO public.profiles (id, email, full_name, role, tier, preferences, is_suspended, created_at, updated_at)
                VALUES (:uid, :email, :name, 'admin', 'premium', CAST('{}' AS jsonb), false, NOW(), NOW())
                ON CONFLICT (id) DO UPDATE SET
                    email = EXCLUDED.email,
                    full_name = EXCLUDED.full_name,
                    role = 'admin',
                    tier = 'premium',
                    is_suspended = false,
                    updated_at = NOW()
                """,
                uid=effective_uid,
                email=clean_email,
                name=effective_name,
            )

            # 5. Hacher le mot de passe avec pgcrypto bcrypt et stocker dans public.admin_credentials
            conn.run(
                """
                INSERT INTO public.admin_credentials (id, email, password_hash, is_super_admin, created_at, updated_at)
                VALUES (:uid, :email, crypt(:password, gen_salt('bf', 8)), true, NOW(), NOW())
                ON CONFLICT (id) DO UPDATE SET
                    email = EXCLUDED.email,
                    password_hash = crypt(:password, gen_salt('bf', 8)),
                    updated_at = NOW()
                """,
                uid=effective_uid,
                email=clean_email,
                password=password,
            )

            # 6. Journal d'audit atomique dans la même transaction
            AdminService.log_audit(
                admin_id=str(effective_uid),
                action="FIRST_ADMIN_REGISTERED",
                target_type="auth",
                target_id=str(effective_uid),
                details={"email": clean_email, "full_name": effective_name, "role": "admin"},
                ip_address=ip_address,
                conn=conn,
            )

        # Invalider le cache profil (uniquement après COMMIT réussi)
        invalidate_user_profile_cache(str(effective_uid))

        # Tenter la synchronisation Supabase Auth si possible
        try:
            from app.database.supabase import supabase
            supabase.auth.sign_up({
                "email": clean_email,
                "password": password,
                "options": {"data": {"full_name": effective_name, "role": "admin"}},
            })
        except Exception as e:
            logger.info("Supabase Auth sync notice: %s", e)

        # Mettre à jour .sd_admin_secret.txt local si présent
        try:
            secret_path = "/home/sekoudiaby433/.sd_admin_secret.txt"
            if os.path.exists(os.path.dirname(secret_path)):
                with open(secret_path, "w", encoding="utf-8") as f:
                    f.write(f"EMAIL={clean_email}\nPASSWORD={password}\nUID={effective_uid}\n")
        except Exception:
            pass

        # Générer le token JWT admin (uniquement après confirmation transactionnelle)
        token = create_admin_access_token(str(effective_uid), clean_email)

        return {
            "access_token": token,
            "token_type": "bearer",
            "admin": {
                "id": str(effective_uid),
                "email": clean_email,
                "role": "admin",
                "full_name": effective_name,
            },
        }

    @staticmethod
    def _audit_admin_login(
        admin_id: str,
        auth_method: str,
        role: str,
        email: str,
        ip_address: Optional[str] = None,
    ) -> None:
        """Tente de tracer ADMIN_LOGIN ; en cas d'échec sans mutation, maintient l'accès et émet logger.critical."""
        try:
            with db_manager.connect() as audit_conn:
                AdminService.log_audit(
                    admin_id=str(admin_id),
                    action="ADMIN_LOGIN",
                    target_type="auth",
                    target_id=str(admin_id),
                    details={
                        "auth_method": auth_method,
                        "role": role,
                        "outcome": "success",
                        "email": email,
                    },
                    ip_address=ip_address,
                    conn=audit_conn,
                )
        except Exception as audit_err:
            logger.critical(
                "ALERTE CRITIQUE AUDIT: échec journalisation ADMIN_LOGIN pour admin_id=%s method=%s (%s)",
                admin_id,
                auth_method,
                type(audit_err).__name__,
            )

    @staticmethod
    def _log_auth_refusal(error_type: str, message: str) -> None:
        """Journalise un refus d'authentification sans jamais masquer l'erreur d'authentification initiale."""
        try:
            AdminService.log_system_error(
                source="admin_auth",
                error_type=error_type,
                message=message,
            )
        except Exception as log_err:
            logger.warning("Échec journalisation refus auth (%s): %s", error_type, type(log_err).__name__)

    @staticmethod
    def _is_supabase_auth_credential_error(err: Exception) -> bool:
        """Distingue un rejet d'identifiants Supabase (4xx) d'une panne du fournisseur."""
        status_code = getattr(err, "status", None) or getattr(err, "status_code", None)
        if isinstance(status_code, int) and 400 <= status_code < 500:
            return True
        msg = str(err).lower()
        return any(
            tok in msg
            for tok in (
                "invalid login credentials",
                "invalid_grant",
                "invalid email or password",
                "email not confirmed",
                "user not found",
            )
        )

    @staticmethod
    def authenticate_admin(email: str, password: str, ip_address: Optional[str] = None) -> Dict[str, Any]:
        """Authentifie un administrateur et génère un jeton JWT avec le rôle effectif."""
        clean_email = email.strip().lower()

        # 1. Vérification sécurisée dans public.admin_credentials (bcrypt pgcrypto)
        with db_manager.connect() as conn:
            rows = conn.run(
                """
                SELECT c.id, c.email, p.full_name, p.role, p.is_suspended,
                       (c.password_hash = crypt(:password, c.password_hash)) AS is_match
                FROM public.admin_credentials c
                LEFT JOIN public.profiles p ON p.id = c.id
                WHERE LOWER(c.email) = :email
                LIMIT 1
                """,
                email=clean_email,
                password=password,
            )

        if rows:
            admin_id, admin_email, full_name, role, is_suspended, is_match = rows[0]
            if is_suspended:
                AdminService._log_auth_refusal(
                    "ACCOUNT_SUSPENDED",
                    f"Tentative connexion admin refusée (compte suspendu) pour {clean_email}",
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Ce compte administrateur a été suspendu."
                )
            if not is_match:
                AdminService._log_auth_refusal(
                    "LOGIN_FAILED",
                    f"Échec authentification admin pour {clean_email} (mot de passe invalide)",
                )
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Mot de passe administrateur incorrect."
                )

            effective_role = role or "admin"
            token = create_admin_access_token(str(admin_id), admin_email, role=effective_role)
            AdminService._audit_admin_login(
                admin_id=str(admin_id),
                auth_method="admin_credentials",
                role=effective_role,
                email=admin_email,
                ip_address=ip_address,
            )
            return {
                "access_token": token,
                "token_type": "bearer",
                "admin": {
                    "id": str(admin_id),
                    "email": admin_email,
                    "role": effective_role,
                    "full_name": full_name or "Super Admin",
                },
            }

        # 2. Vérification via fichier secret officiel (.sd_admin_secret.txt) si présent
        creds = AdminService._read_admin_secret_file()
        secret_email = (creds.get("email") or "").strip().lower()
        secret_password = creds.get("password") or ""
        secret_uid = (creds.get("uid") or "").strip()
        if secret_email and secret_password and secret_uid and clean_email == secret_email:
            if password.strip() == secret_password:
                token = create_admin_access_token(secret_uid, creds["email"], role="admin")
                AdminService._audit_admin_login(
                    admin_id=secret_uid,
                    auth_method="admin_secret_file",
                    role="admin",
                    email=creds["email"],
                    ip_address=ip_address,
                )
                return {
                    "access_token": token,
                    "token_type": "bearer",
                    "admin": {
                        "id": secret_uid,
                        "email": creds["email"],
                        "role": "admin",
                        "full_name": "Administrateur SD",
                    },
                }
            AdminService._log_auth_refusal(
                "SECRET_LOGIN_FAILED",
                f"Échec authentification via secret local pour {clean_email}",
            )

        # 3. Fallback développement (strictement réservé à environment == 'development')
        current_env = (getattr(settings, "environment", None) or "").strip().lower()
        if current_env == "development" and clean_email == "test-admin@sd.media" and password == "TestAdmin2026!":
            token = create_admin_access_token("test-admin-uuid-001", clean_email, role="admin")
            AdminService._audit_admin_login(
                admin_id="test-admin-uuid-001",
                auth_method="dev_fallback",
                role="admin",
                email=clean_email,
                ip_address=ip_address,
            )
            return {
                "access_token": token,
                "token_type": "bearer",
                "admin": {
                    "id": "test-admin-uuid-001",
                    "email": clean_email,
                    "role": "admin",
                    "full_name": "Test Admin",
                },
            }

        # 4. Fallback Supabase Auth
        try:
            from app.database.supabase import supabase
            resp = supabase.auth.sign_in_with_password({
                "email": clean_email,
                "password": password
            })
        except Exception as supa_err:
            if AdminService._is_supabase_auth_credential_error(supa_err):
                resp = None
            else:
                AdminService._log_auth_refusal(
                    "PROVIDER_UNAVAILABLE",
                    f"Panne fournisseur Supabase Auth lors de la connexion admin ({type(supa_err).__name__})",
                )
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Service d'authentification temporairement indisponible.",
                )

        if resp is not None and hasattr(resp, "user") and resp.user:
            user_id = str(resp.user.id)
            with db_manager.connect() as conn:
                p_rows = conn.run(
                    "SELECT role, is_suspended, full_name FROM public.profiles WHERE id = :uid",
                    uid=user_id
                )
            if not p_rows:
                AdminService._log_auth_refusal(
                    "PROFILE_NOT_FOUND",
                    f"Connexion Supabase Auth refusée (profil absent) pour uid={user_id}",
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Profil administrateur introuvable.",
                )
            r_role, is_susp, r_name = p_rows[0]
            if is_susp:
                AdminService._log_auth_refusal(
                    "ACCOUNT_SUSPENDED",
                    f"Connexion Supabase Auth refusée (compte suspendu) pour {clean_email}",
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Ce compte administrateur a été suspendu."
                )
            if r_role not in ("owner", "admin"):
                AdminService._log_auth_refusal(
                    "ROLE_UNAUTHORIZED",
                    f"Connexion Supabase Auth refusée (rôle '{r_role}' non autorisé) pour {clean_email}",
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Accès refusé. Seuls les rôles 'owner' et 'admin' ont accès à cette console.",
                )
            token = create_admin_access_token(user_id, clean_email, role=r_role)
            AdminService._audit_admin_login(
                admin_id=user_id,
                auth_method="supabase_auth",
                role=r_role,
                email=clean_email,
                ip_address=ip_address,
            )
            return {
                "access_token": token,
                "token_type": "bearer",
                "admin": {
                    "id": user_id,
                    "email": clean_email,
                    "role": r_role,
                    "full_name": r_name or "Super Admin",
                },
            }

        AdminService._log_auth_refusal(
            "LOGIN_FAILED",
            f"Tentative de connexion admin échouée pour l'email: {clean_email}",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiants d'administration invalides ou compte inexistant."
        )

    @staticmethod
    def authenticate_admin_google(
        token: Optional[str] = None,
        email: Optional[str] = None,
        full_name: Optional[str] = None,
        user_id: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Authentification administrateur via Google Auth (Supabase OAuth ou Google Identity).
        Règle officielle : Le premier compte Google inscrit est officiellement désigné administrateur en chef.
        Les connexions ultérieures vérifient que le compte possède le rôle 'admin'.
        """
        effective_uid = user_id
        effective_email = email
        effective_name = full_name or "Administrateur SD"

        # 1. Validation stricte du jeton JWT Supabase lorsqu'il est fourni
        if token is not None:
            if not str(token).strip():
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Jeton d'authentification Google invalide.",
                )
            from app.core.security import decode_supabase_jwt
            try:
                payload = decode_supabase_jwt(token)
            except Exception:
                logger.warning("Échec validation JWT Google Supabase (jeton rejeté)")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Jeton d'authentification Google invalide.",
                )

            token_uid = str(payload.get("sub") or payload.get("id") or "").strip()
            if not token_uid:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Jeton d'authentification Google invalide (identifiant manquant).",
                )
            if user_id is not None and str(user_id).strip() and str(user_id).strip() != token_uid:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Incohérence d'identité entre le jeton et l'identifiant fourni.",
                )
            effective_uid = token_uid
            effective_email = payload.get("email") or effective_email
            effective_name = payload.get("user_metadata", {}).get("full_name") or effective_name

        if not effective_uid or not effective_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Identifiant ou email Google manquant.",
            )

        # 2. Vérifier les administrateurs enregistrés en base avec verrou consultatif transactionnel
        effective_role = "admin"
        with db_manager.connect() as conn:
            conn.run("SELECT pg_advisory_xact_lock(9331429)")

            # Vérifier si un owner ou un admin réel (non-placeholder) existe déjà
            existing_admins = conn.run(
                "SELECT id, email, role FROM public.profiles WHERE role IN ('owner', 'admin') AND LOWER(email) != 'admin@sd.media'"
            )

            is_first_admin = (len(existing_admins) == 0)

            # Vérifier le profil de l'utilisateur qui se connecte
            user_rows = conn.run(
                "SELECT id, role, is_suspended, email FROM public.profiles WHERE id = :uid",
                uid=str(effective_uid),
            )

            if is_first_admin:
                # PREMIER COMPTE INSCRIT : DEVIENT OFFICIELLEMENT L'ADMINISTRATEUR
                logger.info("Premier compte Google enregistré désigné comme ADMIN officiel : uid=%s", effective_uid)
                conn.run(
                    """
                    INSERT INTO public.profiles (id, email, full_name, role, tier, preferences, is_suspended, created_at, updated_at)
                    VALUES (:uid, :email, :name, 'admin', 'premium', CAST('{}' AS jsonb), false, NOW(), NOW())
                    ON CONFLICT (id) DO UPDATE SET
                        email = EXCLUDED.email,
                        role = 'admin',
                        tier = 'premium',
                        is_suspended = false,
                        updated_at = NOW()
                    """,
                    uid=str(effective_uid),
                    email=str(effective_email),
                    name=str(effective_name),
                )
                # Rétrograder l'ancien placeholder si présent
                conn.run(
                    "UPDATE public.profiles SET role = 'user' WHERE email = 'admin@sd.media' AND id != :uid",
                    uid=str(effective_uid),
                )
                # Audit strictement atomique dans la même transaction avant COMMIT
                AdminService.log_audit(
                    admin_id=str(effective_uid),
                    action="ADMIN_GOOGLE_LOGIN",
                    target_type="auth",
                    target_id=str(effective_uid),
                    details={
                        "email": effective_email,
                        "is_first_admin": True,
                        "event": "first_admin_promotion",
                    },
                    ip_address=ip_address,
                    conn=conn,
                )
            else:
                # Un owner ou admin existe déjà : vérifier que ce compte est bien owner ou admin
                if not user_rows:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Accès refusé. Ce compte Google n'a pas les droits d'administration.",
                    )
                row_id, role, is_suspended, db_email = user_rows[0]
                if is_suspended:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Compte administrateur suspendu.",
                    )
                if role not in ("owner", "admin"):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Accès refusé. Seuls les rôles 'owner' et 'admin' ont accès à cette console.",
                    )
                effective_role = role

        # Génération du token admin uniquement après confirmation transactionnelle
        admin_jwt = create_admin_access_token(
            str(effective_uid),
            str(effective_email),
            role=effective_role,
        )

        # Pour un administrateur existant (sans mutation de privilège) : stratégie hybride non bloquante avec alerte critique
        if not is_first_admin:
            try:
                with db_manager.connect() as audit_conn:
                    AdminService.log_audit(
                        admin_id=str(effective_uid),
                        action="ADMIN_GOOGLE_LOGIN",
                        target_type="auth",
                        target_id=str(effective_uid),
                        details={"email": effective_email, "is_first_admin": False, "role": effective_role},
                        ip_address=ip_address,
                        conn=audit_conn,
                    )
            except Exception as audit_err:
                logger.critical(
                    "ALERTE CRITIQUE AUDIT: échec journalisation ADMIN_GOOGLE_LOGIN pour admin_id=%s (%s)",
                    effective_uid,
                    type(audit_err).__name__,
                )

        return {
            "access_token": admin_jwt,
            "token_type": "bearer",
            "admin": {
                "id": str(effective_uid),
                "email": effective_email,
                "role": effective_role,
                "full_name": effective_name,
            },
        }

    @staticmethod
    def get_stats() -> AdminStatsResponse:
        """Calcule les statistiques consolidées réelles de SD CHAT AI en une seule requête directe avec télémétrie de latence."""
        now_ts = time.time()
        if _stats_cache["data"] is not None and (now_ts - _stats_cache["timestamp"]) < 10.0:
            return _stats_cache["data"]

        start_t = time.perf_counter()
        with db_manager.connect() as conn:
            query = """
            SELECT
                (SELECT COUNT(*) FROM public.profiles),
                (SELECT COUNT(*) FROM public.profiles WHERE tier = 'free' OR tier IS NULL),
                (SELECT COUNT(*) FROM public.profiles WHERE tier IN ('premium', 'pro')),
                (SELECT COUNT(*) FROM public.profiles WHERE tier = 'vip'),
                (SELECT COUNT(*) FROM public.profiles WHERE tier = 'black'),
                (SELECT COUNT(*) FROM public.profiles WHERE status = 'suspended' OR (is_suspended = true AND (status != 'blocked' OR status IS NULL))),
                (SELECT COUNT(*) FROM public.profiles WHERE status = 'blocked'),
                (SELECT COUNT(*) FROM public.profiles WHERE last_active_at >= NOW() - INTERVAL '5 minutes'),
                (SELECT COUNT(DISTINCT user_id) FROM public.chat_messages WHERE created_at >= NOW() - INTERVAL '24 hours'),
                (SELECT COUNT(DISTINCT user_id) FROM public.chat_messages WHERE created_at >= NOW() - INTERVAL '7 days'),
                (SELECT COUNT(DISTINCT user_id) FROM public.chat_messages WHERE created_at >= NOW() - INTERVAL '30 days'),
                (SELECT COUNT(*) FROM public.profiles WHERE created_at >= NOW() - INTERVAL '24 hours'),
                (SELECT COUNT(*) FROM public.profiles WHERE created_at >= NOW() - INTERVAL '7 days'),
                (SELECT COUNT(*) FROM public.profiles WHERE created_at >= NOW() - INTERVAL '30 days'),
                (SELECT COUNT(*) FROM public.chat_conversations),
                (SELECT COUNT(*) FROM public.chat_messages),
                (SELECT COUNT(*) FROM public.chat_attachments),
                (SELECT COALESCE(SUM(tokens_used), 0) FROM public.chat_user_usage WHERE period_start = CURRENT_DATE),
                (SELECT COALESCE(SUM(messages_sent), 0) FROM public.chat_user_usage WHERE period_start = CURRENT_DATE),
                (SELECT COUNT(*) FROM public.subscriptions WHERE status = 'active' AND plan_id NOT IN ('free', 'default') AND stripe_subscription_id IS NOT NULL AND stripe_subscription_id NOT LIKE 'sub_test_%'),
                (SELECT COALESCE(SUM(CASE WHEN plan_id = 'premium' THEN 9.99 WHEN plan_id = 'vip' THEN 19.99 WHEN plan_id = 'black' THEN 49.99 ELSE 0.0 END), 0.0) FROM public.subscriptions WHERE status = 'active' AND plan_id NOT IN ('free', 'default') AND stripe_subscription_id IS NOT NULL AND stripe_subscription_id NOT LIKE 'sub_test_%'),
                (SELECT COUNT(*) FROM public.user_feedback WHERE status = 'pending')
            """
            rows = conn.run(query)
            db_latency_ms = round((time.perf_counter() - start_t) * 1000, 1)
            r = rows[0] if rows else [0] * 22

            total_users = int(r[0])
            free_users = int(r[1])
            premium_users = int(r[2])
            vip_users = int(r[3])
            black_users = int(r[4])
            suspended_users = int(r[5])
            blocked_users = int(r[6])
            online_users = int(r[7])
            active_24h = int(r[8])
            active_7d = int(r[9])
            active_30d = int(r[10])
            new_24h = int(r[11])
            new_7d = int(r[12])
            new_30d = int(r[13])
            total_conversations = int(r[14])
            total_messages = int(r[15])
            total_attachments = int(r[16])
            total_tokens = int(r[17])
            gemini_requests_today = int(r[18])
            active_subs = int(r[19])
            mrr_eur = round(float(r[20]), 2)
            pending_feedback = int(r[21])

        # Alertes réelles non résolues (hors transaction pour éviter les collisions de pooler)
        try:
            alerts_data = AdminService.get_alerts()
            unread_alerts = alerts_data.get("total_unread", 0)
        except Exception:
            unread_alerts = 0

        server_now = datetime.now(timezone.utc).isoformat()

        stats_res = AdminStatsResponse(
            total_users=total_users,
            active_users_24h=active_24h,
            active_users_7d=active_7d,
            active_users_30d=active_30d,
            new_users_24h=new_24h,
            new_users_7d=new_7d,
            new_users_30d=new_30d,
            online_users_count=online_users,
            total_conversations=total_conversations,
            total_messages=total_messages,
            total_attachments=total_attachments,
            free_users_count=free_users,
            premium_users_count=premium_users,
            vip_users_count=vip_users,
            black_users_count=black_users,
            suspended_users_count=suspended_users,
            blocked_users_count=blocked_users,
            pending_feedback_count=pending_feedback,
            unread_alerts_count=unread_alerts,
            total_tokens_estimated=total_tokens,
            total_gemini_requests_today=gemini_requests_today,
            stripe_active_subscriptions=active_subs,
            stripe_mrr_eur=mrr_eur,
            db_latency_ms=db_latency_ms,
            backend_status="online",
            database_status="connected",
            ai_provider_status="operational",
            backup_status="Supabase Cloud WAL (PITR)",
            server_time_utc=server_now,
        )
        _stats_cache["data"] = stats_res
        _stats_cache["timestamp"] = time.time()
        return stats_res

    @staticmethod
    def list_users(
        search: Optional[str] = None,
        tier: Optional[str] = None,
        status_filter: Optional[str] = None,
        page: int = 1,
        limit: int = 50,
    ) -> AdminUsersListResponse:
        """Retourne la liste paginée des utilisateurs avec statut réel, présence, périphériques et quotas."""
        offset = max(0, (page - 1) * limit)

        where_clauses = ["1=1"]
        params: Dict[str, Any] = {"limit": limit, "offset": offset}

        if search and search.strip():
            where_clauses.append("(p.email ILIKE :search OR p.full_name ILIKE :search OR p.id ILIKE :search)")
            params["search"] = f"%{search.strip()}%"

        if tier and tier in ("free", "premium", "vip", "black", "pro"):
            where_clauses.append("p.tier = :tier")
            params["tier"] = tier

        if status_filter == "suspended":
            where_clauses.append("(p.status = 'suspended' OR (p.is_suspended = true AND (p.status != 'blocked' OR p.status IS NULL)))")
        elif status_filter == "blocked":
            where_clauses.append("p.status = 'blocked'")
        elif status_filter == "active":
            where_clauses.append("(p.status = 'active' OR p.status IS NULL) AND (p.is_suspended = false OR p.is_suspended IS NULL)")
        elif status_filter == "online":
            where_clauses.append("p.last_active_at >= NOW() - INTERVAL '5 minutes'")
        elif status_filter == "offline":
            where_clauses.append("(p.last_active_at IS NULL OR p.last_active_at < NOW() - INTERVAL '5 minutes')")

        where_sql = " AND ".join(where_clauses)

        with db_manager.connect() as conn:
            # Count total
            count_rows = conn.run(
                f"SELECT COUNT(*) FROM public.profiles p WHERE {where_sql}",
                **params
            )
            total_count = int(count_rows[0][0]) if count_rows else 0

            # Fetch rows
            query = f"""
                SELECT
                    p.id,
                    p.email,
                    p.full_name,
                    p.role,
                    p.tier,
                    COALESCE(p.status, CASE WHEN p.is_suspended THEN 'suspended' ELSE 'active' END) as status,
                    COALESCE(p.is_suspended, false) as is_suspended,
                    (p.last_active_at >= NOW() - INTERVAL '5 minutes') as is_online,
                    p.last_active_at,
                    p.last_login_at,
                    p.suspended_until,
                    p.suspension_reason,
                    p.created_at,
                    COALESCE(u.messages_sent, 0) as today_msgs,
                    COALESCE(u.attachments_count, 0) as today_atts,
                    (SELECT COUNT(*) FROM public.chat_conversations c WHERE c.user_id = p.id) as total_convs,
                    (SELECT COUNT(*) FROM public.chat_messages m WHERE m.user_id = p.id) as total_msgs,
                    (SELECT s.status FROM public.subscriptions s WHERE s.user_id = p.id ORDER BY s.updated_at DESC LIMIT 1) as sub_status,
                    (SELECT d.device_name FROM public.devices d WHERE d.user_id = p.id ORDER BY d.last_active_at DESC LIMIT 1) as device_name,
                    (SELECT d.platform FROM public.devices d WHERE d.user_id = p.id ORDER BY d.last_active_at DESC LIMIT 1) as device_platform
                FROM public.profiles p
                LEFT JOIN public.chat_user_usage u
                    ON u.user_id = p.id AND u.period_start = CURRENT_DATE
                WHERE {where_sql}
                ORDER BY p.last_active_at DESC NULLS LAST, p.created_at DESC
                LIMIT :limit OFFSET :offset
            """
            rows = conn.run(query, **params)

        user_items: List[AdminUserItem] = []
        for r in rows:
            user_items.append(
                AdminUserItem(
                    id=str(r[0]),
                    email=r[1],
                    full_name=r[2],
                    role=r[3] or "user",
                    tier=r[4] or "free",
                    status=str(r[5] or "active"),
                    is_suspended=bool(r[6]),
                    is_online=bool(r[7]),
                    last_active_at=r[8],
                    last_login_at=r[9],
                    suspended_until=r[10],
                    suspension_reason=r[11],
                    created_at=r[12],
                    today_messages_used=int(r[13]),
                    today_attachments_used=int(r[14]),
                    total_conversations=int(r[15]),
                    total_messages=int(r[16]),
                    stripe_subscription_status=r[17],
                    device_name=r[18],
                    device_platform=r[19],
                )
            )

        return AdminUsersListResponse(
            users=user_items,
            total_count=total_count,
            page=page,
            limit=limit,
        )

    @staticmethod
    def update_user_status(
        admin_id: str,
        user_id: str,
        is_suspended: bool,
        status_val: Optional[str] = None,
        duration_hours: Optional[int] = None,
        reason: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Suspend, bloque ou réactive un compte utilisateur avec gestion de durée et motif obligatoire."""
        if not is_suspended:
            return AdminService.unblock_user(admin_id=admin_id, user_id=user_id, ip_address=ip_address)
        elif status_val == "blocked":
            return AdminService.block_user(admin_id=admin_id, user_id=user_id, reason=reason or "Bloqué par l'administrateur", ip_address=ip_address)
        else:
            return AdminService.suspend_user(admin_id=admin_id, user_id=user_id, duration_hours=duration_hours, reason=reason, ip_address=ip_address)

    @staticmethod
    def suspend_user(
        admin_id: str,
        user_id: str,
        duration_hours: Optional[int] = None,
        reason: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Suspend temporairement un compte avec durée et motif explicite."""
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, email FROM public.profiles WHERE id = :uid", uid=user_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

            if duration_hours and duration_hours > 0:
                conn.run(
                    """
                    UPDATE public.profiles
                    SET status = 'suspended',
                        is_suspended = true,
                        suspended_until = NOW() + (:dur || ' hours')::interval,
                        suspension_reason = :reason,
                        updated_at = NOW()
                    WHERE id = :uid
                    """,
                    uid=user_id,
                    dur=str(duration_hours),
                    reason=reason or "Suspension temporaire",
                )
            else:
                conn.run(
                    """
                    UPDATE public.profiles
                    SET status = 'suspended',
                        is_suspended = true,
                        suspended_until = NULL,
                        suspension_reason = :reason,
                        updated_at = NOW()
                    WHERE id = :uid
                    """,
                    uid=user_id,
                    reason=reason or "Suspension indéterminée",
                )

            AdminService.log_audit(
                admin_id=admin_id,
                action="USER_SUSPEND",
                target_type="user",
                target_id=user_id,
                details={"duration_hours": duration_hours, "reason": reason},
                ip_address=ip_address,
                conn=conn,
            )

        invalidate_user_profile_cache(user_id)

        return {
            "success": True,
            "user_id": user_id,
            "status": "suspended",
            "is_suspended": True,
            "duration_hours": duration_hours,
            "message": f"Compte suspendu avec succès ({f'pour {duration_hours}h' if duration_hours else 'durée indéterminée'}).",
        }

    @staticmethod
    def block_user(
        admin_id: str,
        user_id: str,
        reason: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Bloque définitivement un compte utilisateur (motif obligatoire)."""
        if not reason or len(reason.strip()) < 3:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Un motif explicite est obligatoire pour bloquer un compte.")

        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, email FROM public.profiles WHERE id = :uid", uid=user_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

            conn.run(
                """
                UPDATE public.profiles
                SET status = 'blocked',
                    is_suspended = true,
                    suspended_until = NULL,
                    suspension_reason = :reason,
                    updated_at = NOW()
                WHERE id = :uid
                """,
                uid=user_id,
                reason=reason.strip(),
            )

            AdminService.log_audit(
                admin_id=admin_id,
                action="USER_BLOCK",
                target_type="user",
                target_id=user_id,
                details={"reason": reason.strip()},
                ip_address=ip_address,
                conn=conn,
            )

        invalidate_user_profile_cache(user_id)

        return {
            "success": True,
            "user_id": user_id,
            "status": "blocked",
            "is_suspended": True,
            "message": "Compte bloqué définitivement.",
        }

    @staticmethod
    def unblock_user(
        admin_id: str,
        user_id: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Réactive un compte suspendu ou bloqué."""
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, email FROM public.profiles WHERE id = :uid", uid=user_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

            conn.run(
                """
                UPDATE public.profiles
                SET status = 'active',
                    is_suspended = false,
                    suspended_until = NULL,
                    suspension_reason = NULL,
                    updated_at = NOW()
                WHERE id = :uid
                """,
                uid=user_id,
            )

            AdminService.log_audit(
                admin_id=admin_id,
                action="USER_UNBLOCK",
                target_type="user",
                target_id=user_id,
                details={"action": "reactivation"},
                ip_address=ip_address,
                conn=conn,
            )

        invalidate_user_profile_cache(user_id)

        return {
            "success": True,
            "user_id": user_id,
            "status": "active",
            "is_suspended": False,
            "message": "Compte réactivé avec succès.",
        }

    @staticmethod
    def update_user_tier(
        admin_id: str,
        user_id: str,
        tier: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ajuste manuellement le statut Free/Premium d'un utilisateur."""
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, email, tier FROM public.profiles WHERE id = :uid", uid=user_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

            old_tier = existing[0][2]
            conn.run(
                """
                UPDATE public.profiles
                SET tier = :tier, updated_at = NOW()
                WHERE id = :uid
                """,
                tier=tier,
                uid=user_id,
            )

            # Synchroniser public.subscriptions
            if tier in ("premium", "pro"):
                now = datetime.now(timezone.utc)
                one_year = now + timedelta(days=365)
                sub_rows = conn.run("SELECT id FROM public.subscriptions WHERE user_id = :uid LIMIT 1", uid=user_id)
                if sub_rows:
                    conn.run(
                        """
                        UPDATE public.subscriptions
                        SET plan_id = :plan, status = 'active', current_period_end = :end, updated_at = NOW()
                        WHERE user_id = :uid
                        """,
                        plan=tier,
                        end=one_year,
                        uid=user_id,
                    )
                else:
                    conn.run(
                        """
                        INSERT INTO public.subscriptions (id, user_id, plan_id, status, current_period_start, current_period_end, created_at, updated_at)
                        VALUES (:id, :uid, :plan, 'active', :start, :end, NOW(), NOW())
                        """,
                        id=str(uuid.uuid4()),
                        uid=user_id,
                        plan=tier,
                        start=now,
                        end=one_year,
                    )
            elif tier == "free":
                conn.run(
                    """
                    UPDATE public.subscriptions
                    SET status = 'canceled', updated_at = NOW()
                    WHERE user_id = :uid
                    """,
                    uid=user_id,
                )

            AdminService.log_audit(
                admin_id=admin_id,
                action="CHANGE_USER_TIER",
                target_type="user",
                target_id=user_id,
                details={"old_tier": old_tier, "new_tier": tier},
                ip_address=ip_address,
                conn=conn,
            )

        invalidate_user_profile_cache(user_id)

        return {
            "success": True,
            "user_id": user_id,
            "tier": tier,
            "message": f"Formule utilisateur mise à jour vers '{tier}' avec succès.",
        }

    @staticmethod
    def list_subscriptions() -> List[AdminSubscriptionItem]:
        """Récupère l'ensemble des abonnements réels synchronisés avec Stripe."""
        with db_manager.connect() as conn:
            query = """
                SELECT
                    s.id,
                    s.user_id,
                    p.email,
                    s.plan_id,
                    s.status,
                    s.stripe_customer_id,
                    s.stripe_subscription_id,
                    s.current_period_end,
                    COALESCE(s.cancel_at_period_end, false)
                FROM public.subscriptions s
                LEFT JOIN public.profiles p ON p.id = s.user_id
                ORDER BY s.updated_at DESC
                LIMIT 100
            """
            rows = conn.run(query)

        items: List[AdminSubscriptionItem] = []
        for r in rows:
            items.append(
                AdminSubscriptionItem(
                    id=str(r[0]),
                    user_id=str(r[1]),
                    user_email=r[2],
                    plan_id=r[3],
                    status=r[4],
                    stripe_customer_id=r[5],
                    stripe_subscription_id=r[6],
                    current_period_end=r[7],
                    cancel_at_period_end=bool(r[8]),
                )
            )
        return items

    @staticmethod
    def get_ai_providers() -> List[AiProviderConfig]:
        """Retourne l'état et la configuration des providers IA (Gemini & futur modèle SD souverain)."""
        raw_key = settings.gemini_api_key or ""
        masked_key = (
            f"{raw_key[:4]}...{raw_key[-4:]}"
            if len(raw_key) > 8
            else ("****" if raw_key else "Non configurée")
        )

        return [
            AiProviderConfig(
                id="gemini_v1",
                name="Google Gemini V1 (Actif)",
                provider_type="gemini",
                is_active=True,
                model_name=settings.gemini_model,
                status="Opérationnel",
                masked_api_key=masked_key,
                description="Moteur d'inférence de pointe pour le chat haute fidélité et le streaming SSE.",
            ),
            AiProviderConfig(
                id="sd_core_v1",
                name="SD LLM Core (Modèle Propriétaire SD)",
                provider_type="sd_core",
                is_active=False,
                model_name="sd-ai-core-v1",
                status="Architecture prête",
                masked_api_key="Souverain / Interne",
                description="Futur modèle d'IA souverain de l'écosystème SD (« SD — Build the Future with AI »).",
            ),
        ]

    @staticmethod
    def get_quota_settings() -> QuotaSettings:
        """Retourne la configuration actuelle des quotas globaux."""
        return QuotaSettings(**_runtime_quota_settings)

    @staticmethod
    def update_quota_settings(
        admin_id: str,
        new_settings: QuotaSettings,
        ip_address: Optional[str] = None,
    ) -> QuotaSettings:
        """Met à jour les paramètres de quotas en mémoire et audite l'opération."""
        global _runtime_quota_settings
        _runtime_quota_settings = new_settings.model_dump()

        AdminService.log_audit(
            admin_id=admin_id,
            action="UPDATE_QUOTA_SETTINGS",
            target_type="system_settings",
            target_id="quotas",
            details=_runtime_quota_settings,
            ip_address=ip_address,
        )
        return new_settings

    @staticmethod
    def list_error_logs(limit: int = 50) -> List[SystemErrorLogItem]:
        """Retourne les erreurs système et IA enregistrées."""
        with db_manager.connect() as conn:
            rows = conn.run(
                """
                SELECT id, source, error_type, message, user_id, created_at
                FROM public.system_error_logs
                ORDER BY created_at DESC
                LIMIT :limit
                """,
                limit=limit,
            )

        items: List[SystemErrorLogItem] = []
        for r in rows:
            items.append(
                SystemErrorLogItem(
                    id=str(r[0]),
                    source=r[1],
                    error_type=r[2],
                    message=r[3],
                    user_id=str(r[4]) if r[4] else None,
                    created_at=r[5],
                )
            )
        return items

    @staticmethod
    def list_audit_logs(limit: int = 50) -> List[AdminAuditLogItem]:
        """Retourne le journal des actions administratives."""
        with db_manager.connect() as conn:
            rows = conn.run(
                """
                SELECT id, admin_id, action, target_type, target_id, details, created_at
                FROM public.admin_audit_logs
                ORDER BY created_at DESC
                LIMIT :limit
                """,
                limit=limit,
            )

        items: List[AdminAuditLogItem] = []
        for r in rows:
            details_val = r[5] if isinstance(r[5], dict) else {}
            items.append(
                AdminAuditLogItem(
                    id=str(r[0]),
                    admin_id=r[1],
                    action=r[2],
                    target_type=r[3],
                    target_id=r[4],
                    details=details_val,
                    created_at=r[6],
                )
            )
        return items

    @staticmethod
    def log_system_error(
        source: str,
        error_type: str,
        message: str,
        details: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
    ):
        """Enregistre une erreur système ou d'IA en base de données."""
        import json
        try:
            with db_manager.connect() as conn:
                conn.run(
                    """
                    INSERT INTO public.system_error_logs (id, source, error_type, message, details, user_id, created_at)
                    VALUES (:id, :source, :etype, :msg, CAST(:det AS jsonb), :uid, NOW())
                    """,
                    id=str(uuid.uuid4()),
                    source=source,
                    etype=error_type,
                    msg=message,
                    det=json.dumps(details or {}),
                    uid=user_id,
                )
        except Exception as e:
            logger.error("Échec écriture system_error_log: %s", e)

    @staticmethod
    def log_audit(
        admin_id: str,
        action: str,
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        conn: Any = None,
    ):
        """Enregistre une action administrative dans la piste d'audit."""
        import json

        query = """
        INSERT INTO public.admin_audit_logs (id, admin_id, action, target_type, target_id, details, ip_address, created_at)
        VALUES (:id, :aid, :act, :ttype, :tid, CAST(:det AS jsonb), :ip, NOW())
        """
        params = dict(
            id=str(uuid.uuid4()),
            aid=admin_id,
            act=action,
            ttype=target_type,
            tid=target_id,
            det=json.dumps(details or {}),
            ip=ip_address,
        )
        if conn is not None:
            try:
                conn.run(query, **params)
            except Exception as e:
                logger.error("Échec écriture admin_audit_log (transaction partagée): %s", e)
                raise
            return

        try:
            with db_manager.connect() as c:
                c.run(query, **params)
        except Exception as e:
            logger.error("Échec écriture admin_audit_log: %s", e)

    @staticmethod
    def get_analytics(
        period: str = "7d",
        tier_filter: str = "all",
        provider_filter: str = "all",
    ) -> AdminAnalyticsResponse:
        """
        Calcule les analyses d'usage IA et statistiques réelles de SD CHAT AI :
        - Inférences Gemini réelles (tokens prompt/completion, coûts estimés, latences, TTFT)
        - Évolution temporelle (jour, semaine, mois)
        - Répartition Free vs Premium
        - Consommation des quotas et plafonds
        - Erreurs Gemini et streaming
        - Conversations et pièces jointes (volumes et types MIME)
        - Métriques multi-modèles / futurs providers
        - Respect strict de la confidentialité (masquage email, aucun message privé)
        """
        intervals = {
            "24h": "24 hours",
            "7d": "7 days",
            "30d": "30 days",
            "90d": "90 days",
            "all": "100 years",
        }
        interval_str = intervals.get(period, "7d")
        is_hourly = (period == "24h")
        date_trunc_unit = "hour" if is_hourly else "day"
        date_format = "HH24:00" if is_hourly else "YYYY-MM-DD"

        # Clauses de filtrage dynamique
        m_tier_clause = ""
        p_tier_clause = ""
        if tier_filter == "free":
            m_tier_clause = "AND m.user_tier = 'free'"
            p_tier_clause = "AND (p.tier = 'free' OR p.tier IS NULL)"
        elif tier_filter == "premium":
            m_tier_clause = "AND m.user_tier IN ('premium', 'pro')"
            p_tier_clause = "AND p.tier IN ('premium', 'pro')"

        m_provider_clause = ""
        if provider_filter == "gemini":
            m_provider_clause = "AND m.provider = 'gemini'"
        elif provider_filter == "sd_core":
            m_provider_clause = "AND m.provider = 'sd_core'"

        with db_manager.connect() as conn:
            # 1. Résumé IA depuis public.ai_request_metrics
            query_ai_summary = f"""
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE m.status = 'success'),
                    COUNT(*) FILTER (WHERE m.status = 'error'),
                    COUNT(*) FILTER (WHERE m.status = 'streaming_interrupted'),
                    COALESCE(SUM(m.prompt_tokens), 0),
                    COALESCE(SUM(m.completion_tokens), 0),
                    COALESCE(SUM(m.total_tokens), 0),
                    COALESCE(AVG(m.latency_ms), 0),
                    COALESCE(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY m.latency_ms), 0),
                    COALESCE(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY m.latency_ms), 0),
                    COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY m.latency_ms), 0),
                    COALESCE(PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY m.latency_ms), 0),
                    COALESCE(AVG(m.ttft_ms), 0),
                    COALESCE(SUM(m.estimated_cost_usd), 0)
                FROM public.ai_request_metrics m
                WHERE m.created_at >= NOW() - INTERVAL '{interval_str}'
                {m_tier_clause}
                {m_provider_clause}
            """
            rows_ai = conn.run(query_ai_summary)
            ai_data = rows_ai[0] if rows_ai else [0] * 14

            total_requests = int(ai_data[0])
            success_requests = int(ai_data[1])
            error_requests = int(ai_data[2])
            streaming_interrupted = int(ai_data[3])
            prompt_tokens = int(ai_data[4])
            completion_tokens = int(ai_data[5])
            total_tokens = int(ai_data[6])
            avg_latency = round(float(ai_data[7]), 2)
            median_latency = round(float(ai_data[8]), 2)
            p90_latency = round(float(ai_data[9]), 2)
            p95_latency = round(float(ai_data[10]), 2)
            p99_latency = round(float(ai_data[11]), 2)
            avg_ttft = round(float(ai_data[12]), 2)
            cost_usd = round(float(ai_data[13]), 6)
            cost_eur = round(cost_usd * 0.92, 6)

            success_rate = (
                round((success_requests / total_requests * 100), 2)
                if total_requests > 0
                else 100.0
            )
            streaming_reliability = (
                round(((total_requests - error_requests - streaming_interrupted) / total_requests * 100), 2)
                if total_requests > 0
                else 100.0
            )

            # 2. Messages globaux (utilisateurs et assistants)
            query_msgs = f"""
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE msg.role = 'user'),
                    COUNT(*) FILTER (WHERE msg.role = 'assistant')
                FROM public.chat_messages msg
                LEFT JOIN public.profiles p ON p.id = msg.user_id
                WHERE msg.created_at >= NOW() - INTERVAL '{interval_str}'
                {p_tier_clause}
            """
            rows_msgs = conn.run(query_msgs)
            total_msgs = int(rows_msgs[0][0]) if rows_msgs else 0
            user_msgs = int(rows_msgs[0][1]) if rows_msgs else 0
            assistant_msgs = int(rows_msgs[0][2]) if rows_msgs else 0

            # 3. Conversations
            query_convs = f"""
                SELECT
                    COUNT(*),
                    COALESCE(AVG(msg_count), 0),
                    COALESCE(MAX(msg_count), 0)
                FROM (
                    SELECT c.id, COUNT(m.id) as msg_count
                    FROM public.chat_conversations c
                    LEFT JOIN public.profiles p ON p.id = c.user_id
                    LEFT JOIN public.chat_messages m ON m.conversation_id = c.id
                    WHERE c.created_at >= NOW() - INTERVAL '{interval_str}'
                    {p_tier_clause}
                    GROUP BY c.id
                ) sub
            """
            rows_convs = conn.run(query_convs)
            total_conversations = int(rows_convs[0][0]) if rows_convs else 0
            avg_msgs_per_conv = round(float(rows_convs[0][1]), 1) if rows_convs else 0.0
            max_msgs_in_conv = int(rows_convs[0][2]) if rows_convs else 0

            # 4. Pièces jointes
            query_atts = f"""
                SELECT
                    COUNT(*),
                    COALESCE(SUM(a.file_size_bytes), 0)
                FROM public.chat_attachments a
                LEFT JOIN public.profiles p ON p.id = a.user_id
                WHERE a.created_at >= NOW() - INTERVAL '{interval_str}'
                {p_tier_clause}
            """
            rows_atts = conn.run(query_atts)
            total_attachments = int(rows_atts[0][0]) if rows_atts else 0
            total_attachments_bytes = int(rows_atts[0][1]) if rows_atts else 0
            total_storage_mb = round(total_attachments_bytes / (1024 * 1024), 2)

            # Distribution MIME Types
            query_mime = f"""
                SELECT
                    COALESCE(a.mime_type, 'Autre') as mtype,
                    COUNT(*),
                    COALESCE(SUM(a.file_size_bytes), 0)
                FROM public.chat_attachments a
                LEFT JOIN public.profiles p ON p.id = a.user_id
                WHERE a.created_at >= NOW() - INTERVAL '{interval_str}'
                {p_tier_clause}
                GROUP BY mtype
                ORDER BY COUNT(*) DESC
                LIMIT 8
            """
            rows_mime = conn.run(query_mime)
            mime_distribution = [
                {
                    "mime_type": str(r[0]),
                    "count": int(r[1]),
                    "total_size_kb": round(int(r[2]) / 1024, 1),
                }
                for r in rows_mime
            ]

            # 5. Série temporelle (évolution jour / heure)
            query_ts = f"""
                SELECT
                    to_char(date_trunc('{date_trunc_unit}', m.created_at), '{date_format}') as plabel,
                    COUNT(*),
                    COALESCE(SUM(m.total_tokens), 0),
                    COALESCE(SUM(m.estimated_cost_usd), 0),
                    COALESCE(AVG(m.latency_ms), 0),
                    COUNT(*) FILTER (WHERE m.status != 'success')
                FROM public.ai_request_metrics m
                WHERE m.created_at >= NOW() - INTERVAL '{interval_str}'
                {m_tier_clause}
                {m_provider_clause}
                GROUP BY plabel
                ORDER BY plabel ASC
            """
            rows_ts = conn.run(query_ts)
            time_series = [
                AnalyticsTimeSeriesPoint(
                    period_label=str(r[0]),
                    requests=int(r[1]),
                    messages=int(r[1]) * 2,
                    tokens=int(r[2]),
                    cost_usd=round(float(r[3]), 6),
                    avg_latency_ms=round(float(r[4]), 1),
                    errors=int(r[5]),
                )
                for r in rows_ts
            ]

            # 6. Répartition Free vs Premium (agrégations optimisées en batch)
            rows_tier_users = conn.run("""
                SELECT
                    COUNT(*) FILTER (WHERE tier = 'free' OR tier IS NULL),
                    COUNT(*) FILTER (WHERE tier IN ('premium', 'pro'))
                FROM public.profiles
            """)
            free_users_cnt = int(rows_tier_users[0][0]) if rows_tier_users else 0
            prem_users_cnt = int(rows_tier_users[0][1]) if rows_tier_users else 0

            rows_tier_ai = conn.run(f"""
                SELECT
                    CASE WHEN m.user_tier IN ('premium', 'pro') THEN 'premium' ELSE 'free' END as t_group,
                    COUNT(*),
                    COALESCE(SUM(m.total_tokens), 0),
                    COALESCE(SUM(m.estimated_cost_usd), 0)
                FROM public.ai_request_metrics m
                WHERE m.created_at >= NOW() - INTERVAL '{interval_str}'
                GROUP BY t_group
            """)
            tier_ai_map = {r[0]: (int(r[1]), int(r[2]), float(r[3])) for r in rows_tier_ai}

            rows_tier_msgs = conn.run(f"""
                SELECT
                    CASE WHEN p.tier IN ('premium', 'pro') THEN 'premium' ELSE 'free' END as t_group,
                    COUNT(*)
                FROM public.chat_messages msg
                LEFT JOIN public.profiles p ON p.id = msg.user_id
                WHERE msg.created_at >= NOW() - INTERVAL '{interval_str}'
                GROUP BY t_group
            """)
            tier_msgs_map = {r[0]: int(r[1]) for r in rows_tier_msgs}

            rows_tier_atts = conn.run(f"""
                SELECT
                    CASE WHEN p.tier IN ('premium', 'pro') THEN 'premium' ELSE 'free' END as t_group,
                    COUNT(*)
                FROM public.chat_attachments a
                LEFT JOIN public.profiles p ON p.id = a.user_id
                WHERE a.created_at >= NOW() - INTERVAL '{interval_str}'
                GROUP BY t_group
            """)
            tier_atts_map = {r[0]: int(r[1]) for r in rows_tier_atts}

            rows_tier_usage = conn.run("""
                SELECT
                    CASE WHEN p.tier IN ('premium', 'pro') THEN 'premium' ELSE 'free' END as t_group,
                    COALESCE(SUM(u.messages_sent), 0)
                FROM public.chat_user_usage u
                LEFT JOIN public.profiles p ON p.id = u.user_id
                WHERE u.period_start = CURRENT_DATE
                GROUP BY t_group
            """)
            tier_usage_map = {r[0]: int(r[1]) for r in rows_tier_usage}

            free_limit_per_user = _runtime_quota_settings.get("free_messages_limit", 20)
            prem_limit_per_user = _runtime_quota_settings.get("premium_messages_limit", 500)

            free_ai = tier_ai_map.get("free", (0, 0, 0.0))
            free_msgs = tier_msgs_map.get("free", 0)
            free_atts = tier_atts_map.get("free", 0)
            free_today_used = tier_usage_map.get("free", 0)
            free_pool = free_users_cnt * free_limit_per_user

            free_tier_stats = TierAnalyticsItem(
                tier="free",
                users_count=free_users_cnt,
                messages_count=free_msgs,
                requests_count=free_ai[0],
                tokens_count=free_ai[1],
                avg_messages_per_user=round(free_msgs / free_users_cnt, 1) if free_users_cnt > 0 else 0.0,
                quota_limit_per_user=free_limit_per_user,
                quota_used_today=free_today_used,
                quota_remaining_today=max(0, free_pool - free_today_used),
                attachments_count=free_atts,
                estimated_cost_usd=round(free_ai[2], 6),
            )

            prem_ai = tier_ai_map.get("premium", (0, 0, 0.0))
            prem_msgs = tier_msgs_map.get("premium", 0)
            prem_atts = tier_atts_map.get("premium", 0)
            prem_today_used = tier_usage_map.get("premium", 0)
            prem_pool = prem_users_cnt * prem_limit_per_user

            premium_tier_stats = TierAnalyticsItem(
                tier="premium",
                users_count=prem_users_cnt,
                messages_count=prem_msgs,
                requests_count=prem_ai[0],
                tokens_count=prem_ai[1],
                avg_messages_per_user=round(prem_msgs / prem_users_cnt, 1) if prem_users_cnt > 0 else 0.0,
                quota_limit_per_user=prem_limit_per_user,
                quota_used_today=prem_today_used,
                quota_remaining_today=max(0, prem_pool - prem_today_used),
                attachments_count=prem_atts,
                estimated_cost_usd=round(prem_ai[2], 6),
            )


            # 7. Quota Analytics & Top consommateurs
            rows_top_users = conn.run(
                """
                SELECT
                    p.id,
                    p.email,
                    COALESCE(p.tier, 'free') as tier,
                    COALESCE(u.messages_sent, 0) as msgs_today,
                    COALESCE(u.attachments_count, 0) as atts_today,
                    (SELECT COUNT(*) FROM public.chat_messages m WHERE m.user_id = p.id) as total_msgs
                FROM public.profiles p
                LEFT JOIN public.chat_user_usage u ON u.user_id = p.id AND u.period_start = CURRENT_DATE
                ORDER BY msgs_today DESC, total_msgs DESC
                LIMIT 8
                """
            )
            top_consumers = []
            users_above_80 = 0
            users_exhausted = 0

            for r in rows_top_users:
                u_tier = r[2]
                limit = (
                    _runtime_quota_settings.get("premium_messages_limit", 500)
                    if u_tier in ("premium", "pro")
                    else _runtime_quota_settings.get("free_messages_limit", 20)
                )
                used = int(r[3])
                pct = round((used / limit * 100), 1) if limit > 0 else 0.0
                if pct >= 80.0:
                    users_above_80 += 1
                if pct >= 100.0:
                    users_exhausted += 1

                # Confidentialité : masquage partiel de l'email
                raw_email = r[1] or ""
                if "@" in raw_email:
                    parts = raw_email.split("@")
                    masked_email = f"{parts[0][:2]}***@{parts[1]}"
                else:
                    masked_email = raw_email[:3] + "***" if raw_email else "Anonyme"

                top_consumers.append({
                    "user_id": str(r[0])[:8] + "...",
                    "masked_email": masked_email,
                    "tier": u_tier,
                    "today_messages": used,
                    "today_attachments": int(r[4]),
                    "quota_limit": limit,
                    "consumption_percent": pct,
                    "total_messages": int(r[5]),
                })

            quota_analytics = QuotaAnalytics(
                free_quota_consumed_today=free_tier_stats.quota_used_today,
                free_quota_pool_limit=free_tier_stats.quota_limit_per_user * free_tier_stats.users_count,
                premium_quota_consumed_today=premium_tier_stats.quota_used_today,
                premium_quota_pool_limit=premium_tier_stats.quota_limit_per_user * premium_tier_stats.users_count,
                users_above_80_percent=users_above_80,
                users_exhausted_quota=users_exhausted,
                top_quota_consumers=top_consumers,
            )

            # 8. Erreurs IA et Système
            rows_err_types = conn.run(
                f"""
                SELECT
                    error_type,
                    COUNT(*),
                    MAX(created_at)
                FROM public.system_error_logs
                WHERE created_at >= NOW() - INTERVAL '{interval_str}'
                GROUP BY error_type
                ORDER BY COUNT(*) DESC
                """
            )
            total_err_count = sum(int(r[1]) for r in rows_err_types)
            err_items = [
                ErrorAnalyticsItem(
                    error_type=str(r[0]),
                    count=int(r[1]),
                    percentage=round((int(r[1]) / total_err_count * 100), 1) if total_err_count > 0 else 0.0,
                    last_occurred=r[2],
                )
                for r in rows_err_types
            ]

            rows_err_sources = conn.run(
                f"""
                SELECT
                    source,
                    COUNT(*)
                FROM public.system_error_logs
                WHERE created_at >= NOW() - INTERVAL '{interval_str}'
                GROUP BY source
                ORDER BY COUNT(*) DESC
                """
            )
            err_sources = [{"source": str(r[0]), "count": int(r[1])} for r in rows_err_sources]

            rows_recent_errs = conn.run(
                """
                SELECT id, source, error_type, message, user_id, created_at
                FROM public.system_error_logs
                ORDER BY created_at DESC
                LIMIT 8
                """
            )
            recent_errors_data = [
                SystemErrorLogItem(
                    id=str(r[0]),
                    source=r[1],
                    error_type=r[2],
                    message=r[3],
                    user_id=str(r[4]) if r[4] else None,
                    created_at=r[5],
                )
                for r in rows_recent_errs
            ]


            total_ops = total_requests + total_err_count
            error_rate_pct = round((total_err_count / total_ops * 100), 2) if total_ops > 0 else 0.0

            errors_analytics = ErrorAnalytics(
                total_errors=total_err_count,
                error_rate_pct=error_rate_pct,
                by_type=err_items,
                by_source=err_sources,
                recent_errors=recent_errors_data,
            )

            # 9. Performance & Modèles
            rows_models = conn.run(
                f"""
                SELECT
                    m.model,
                    m.provider,
                    COUNT(*),
                    COALESCE(AVG(m.latency_ms), 0),
                    COALESCE(AVG(m.ttft_ms), 0)
                FROM public.ai_request_metrics m
                WHERE m.created_at >= NOW() - INTERVAL '{interval_str}'
                {m_tier_clause}
                {m_provider_clause}
                GROUP BY m.model, m.provider
                """
            )
            by_model = [
                {
                    "model": str(r[0]),
                    "provider": str(r[1]),
                    "requests_count": int(r[2]),
                    "avg_latency_ms": round(float(r[3]), 1),
                    "avg_ttft_ms": round(float(r[4]), 1),
                }
                for r in rows_models
            ]

            performance_analytics = PerformanceAnalytics(
                avg_latency_ms=avg_latency,
                median_latency_ms=median_latency,
                p90_latency_ms=p90_latency,
                p95_latency_ms=p95_latency,
                p99_latency_ms=p99_latency,
                avg_ttft_ms=avg_ttft,
                streaming_reliability_pct=streaming_reliability,
                streaming_issues_count=streaming_interrupted,
                by_model=by_model,
            )

            # 10. Conversations & Pièces jointes
            conversations_attachments = ConversationsAndAttachmentsAnalytics(
                total_conversations=total_conversations,
                avg_messages_per_conversation=avg_msgs_per_conv,
                max_messages_in_conversation=max_msgs_in_conv,
                total_attachments=total_attachments,
                total_storage_bytes=total_attachments_bytes,
                total_storage_mb=total_storage_mb,
                mime_types=mime_distribution,
            )

            # 11. Providers & Modèles détaillés (Supervision temps réel, fallbacks, latences et coûts)
            query_providers_detail = f"""
                SELECT
                    m.provider,
                    m.model,
                    COUNT(DISTINCT COALESCE(m.request_id, m.id::text)) as req_cnt,
                    COUNT(*) as att_cnt,
                    COUNT(*) FILTER (WHERE m.status = 'success') as succ_cnt,
                    COUNT(*) FILTER (WHERE m.status IN ('error', 'failed')) as err_cnt,
                    COUNT(*) FILTER (WHERE m.status = 'streaming_interrupted') as int_cnt,
                    COUNT(*) FILTER (WHERE m.status = 'timeout') as to_cnt,
                    COALESCE(SUM(m.prompt_tokens), 0) as p_tok,
                    COALESCE(SUM(m.completion_tokens), 0) as c_tok,
                    COALESCE(SUM(m.total_tokens), 0) as tot_tok,
                    COALESCE(AVG(m.latency_ms), 0) as avg_lat,
                    COALESCE(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY m.latency_ms), 0) as med_lat,
                    COALESCE(AVG(m.ttft_ms), 0) as avg_ttft,
                    COUNT(*) FILTER (WHERE m.is_fallback = true) as fb_cnt,
                    COALESCE(SUM(m.estimated_cost_usd), 0) as cost_usd,
                    MAX(m.created_at) as last_act,
                    MAX(m.error_message) as sample_err
                FROM public.ai_request_metrics m
                WHERE m.created_at >= NOW() - INTERVAL '{interval_str}'
                {m_tier_clause}
                {m_provider_clause}
                GROUP BY m.provider, m.model
                ORDER BY req_cnt DESC
            """
            rows_prov_detail = conn.run(query_providers_detail)

            from app.ai.models_catalog import ModelsCatalog
            from app.ai.gateway.circuit_breaker import circuit_breaker
            from app.ai.gateway.router import ai_gateway_router

            seen_models = set()
            providers_analytics = []

            for r in rows_prov_detail:
                prov_name = str(r[0])
                mod_name = str(r[1])
                seen_models.add(mod_name)

                req_count = int(r[2])
                att_count = int(r[3])
                succ_count = int(r[4])
                err_count = int(r[5])
                int_count = int(r[6])
                to_count = int(r[7])
                p_tok = int(r[8])
                c_tok = int(r[9])
                tot_tok = int(r[10])
                p_avg_lat = round(float(r[11]), 1)
                p_med_lat = round(float(r[12]), 1)
                p_avg_ttft = round(float(r[13]), 1)
                fb_count = int(r[14])
                p_cost_usd = round(float(r[15]), 6)
                last_act = r[16]
                last_err = str(r[17])[:150] if r[17] else None

                succ_rate = round((succ_count / att_count * 100), 2) if att_count > 0 else 100.0

                p_pricing = ModelsCatalog.get_pricing_info(mod_name)
                cost_status = "estimated" if p_pricing["has_pricing"] else "insufficient_data"

                cb_state = circuit_breaker.get_state(prov_name)
                prov_inst = ai_gateway_router.get_provider_instance(prov_name)
                is_configured = prov_inst.get_provider_status().get("is_configured", False) if prov_inst else False

                if not is_configured:
                    h_status = "unavailable"
                elif cb_state == "OPEN":
                    h_status = "unavailable"
                elif cb_state == "HALF_OPEN" or succ_rate < 80.0:
                    h_status = "degraded"
                elif succ_count > 0:
                    h_status = "available"
                else:
                    h_status = "unknown"

                providers_analytics.append(
                    ProviderAnalyticsItem(
                        provider=prov_name,
                        model=mod_name,
                        requests_count=req_count,
                        attempts_count=att_count,
                        success_count=succ_count,
                        error_count=err_count,
                        interrupted_count=int_count,
                        timeout_count=to_count,
                        success_rate_pct=succ_rate,
                        prompt_tokens=p_tok,
                        completion_tokens=c_tok,
                        tokens_count=tot_tok,
                        avg_latency_ms=p_avg_lat,
                        median_latency_ms=p_med_lat,
                        avg_ttft_ms=p_avg_ttft,
                        fallbacks_count=fb_count,
                        estimated_cost_usd=p_cost_usd,
                        cost_status=cost_status,
                        pricing_effective_date=p_pricing["effective_date"],
                        input_rate_per_million=p_pricing["cost_input_per_million"],
                        output_rate_per_million=p_pricing["cost_output_per_million"],
                        last_activity_at=last_act,
                        health_status=h_status,
                        last_error=last_err or circuit_breaker.get_last_error(prov_name),
                        is_active=True,
                    )
                )

            # S'assurer que les modèles actifs officiels non interrogés dans la période apparaissent également
            for m_active in ModelsCatalog.list_active_models():
                if m_active["model_id"] not in seen_models:
                    p_name = m_active["provider"]
                    prov_inst = ai_gateway_router.get_provider_instance(p_name)
                    is_conf = prov_inst.get_provider_status().get("is_configured", False) if prov_inst else False
                    p_pricing = ModelsCatalog.get_pricing_info(m_active["model_id"])
                    providers_analytics.append(
                        ProviderAnalyticsItem(
                            provider=p_name,
                            model=m_active["model_id"],
                            requests_count=0,
                            attempts_count=0,
                            success_count=0,
                            error_count=0,
                            interrupted_count=0,
                            timeout_count=0,
                            success_rate_pct=100.0,
                            prompt_tokens=0,
                            completion_tokens=0,
                            tokens_count=0,
                            avg_latency_ms=0.0,
                            median_latency_ms=0.0,
                            avg_ttft_ms=0.0,
                            fallbacks_count=0,
                            estimated_cost_usd=0.0,
                            cost_status="estimated" if p_pricing["has_pricing"] else "insufficient_data",
                            pricing_effective_date=p_pricing["effective_date"],
                            input_rate_per_million=p_pricing["cost_input_per_million"],
                            output_rate_per_million=p_pricing["cost_output_per_million"],
                            last_activity_at=None,
                            health_status="available" if is_conf else "unavailable",
                            last_error=None,
                            is_active=True,
                        )
                    )

            # Inclure le modèle souverain SD Core
            providers_analytics.append(
                ProviderAnalyticsItem(
                    provider="sd_core",
                    model="sd-ai-core-v1",
                    requests_count=0,
                    attempts_count=0,
                    success_count=0,
                    error_count=0,
                    interrupted_count=0,
                    timeout_count=0,
                    success_rate_pct=100.0,
                    prompt_tokens=0,
                    completion_tokens=0,
                    tokens_count=0,
                    avg_latency_ms=0.0,
                    median_latency_ms=0.0,
                    avg_ttft_ms=0.0,
                    fallbacks_count=0,
                    estimated_cost_usd=0.0,
                    cost_status="insufficient_data",
                    pricing_effective_date="2026-09-24T00:00:00Z",
                    input_rate_per_million=0.0,
                    output_rate_per_million=0.0,
                    last_activity_at=None,
                    health_status="unknown",
                    last_error=None,
                    is_active=False,
                )
            )

            # Récupérer les seuils configurés
            thresholds = AdminService.get_ai_alert_thresholds()

        summary = AnalyticsSummary(
            total_requests=total_requests,
            success_requests=success_requests,
            error_requests=error_requests,
            streaming_interrupted=streaming_interrupted,
            success_rate_pct=success_rate,
            total_messages=total_msgs,
            user_messages=user_msgs,
            assistant_messages=assistant_msgs,
            total_conversations=total_conversations,
            total_prompt_tokens=prompt_tokens,
            total_completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            avg_latency_ms=avg_latency,
            median_latency_ms=median_latency,
            p95_latency_ms=p95_latency,
            avg_ttft_ms=avg_ttft,
            estimated_cost_usd=cost_usd,
            estimated_cost_eur=cost_eur,
            total_attachments=total_attachments,
            total_attachments_bytes=total_attachments_bytes,
        )

        return AdminAnalyticsResponse(
            period=period,
            tier_filter=tier_filter,
            provider_filter=provider_filter,
            timezone="UTC",
            summary=summary,
            time_series=time_series,
            tier_breakdown={"free": free_tier_stats, "premium": premium_tier_stats},
            quota_analytics=quota_analytics,
            performance=performance_analytics,
            errors_analytics=errors_analytics,
            conversations_attachments=conversations_attachments,
            providers=providers_analytics,
            thresholds=thresholds,
        )

    # ====================================================================
    # GESTION DES COMMENTAIRES & SIGNALEMENTS (FEEDBACK CENTER)
    # ====================================================================

    @staticmethod
    def list_feedback(
        status_filter: Optional[str] = None,
        category: Optional[str] = None,
        page: int = 1,
        limit: int = 50,
    ) -> AdminFeedbackListResponse:
        """Retourne la liste paginée des commentaires et signalements d'utilisateurs."""
        offset = max(0, (page - 1) * limit)
        where_clauses = ["1=1"]
        params: Dict[str, Any] = {"limit": limit, "offset": offset}

        if status_filter and status_filter.strip():
            where_clauses.append("status = :status")
            params["status"] = status_filter.strip()

        if category and category.strip():
            where_clauses.append("category = :category")
            params["category"] = category.strip()

        where_sql = " AND ".join(where_clauses)

        with db_manager.connect() as conn:
            cnt_row = conn.run(f"SELECT COUNT(*) FROM public.user_feedback WHERE {where_sql}", **params)
            total_count = int(cnt_row[0][0]) if cnt_row else 0

            rows = conn.run(
                f"""
                SELECT
                    id, user_id, email, category, subject, description,
                    device_info, screenshot_url, status, admin_reply,
                    replied_at, replied_by, created_at
                FROM public.user_feedback
                WHERE {where_sql}
                ORDER BY 
                    CASE WHEN status = 'pending' THEN 0 WHEN status = 'in_progress' THEN 1 ELSE 2 END,
                    created_at DESC
                LIMIT :limit OFFSET :offset
                """,
                **params
            )

        items = []
        for r in rows:
            items.append(
                AdminFeedbackItem(
                    id=str(r[0]),
                    user_id=str(r[1]) if r[1] else None,
                    email=r[2],
                    category=r[3] or "general",
                    subject=r[4] or "Sans objet",
                    description=r[5] or "",
                    device_info=r[6] if isinstance(r[6], dict) else None,
                    screenshot_url=r[7],
                    status=r[8] or "pending",
                    admin_reply=r[9],
                    replied_at=r[10],
                    replied_by=r[11],
                    created_at=r[12],
                )
            )

        return AdminFeedbackListResponse(
            feedback=items,
            total_count=total_count,
            page=page,
            limit=limit,
        )

    @staticmethod
    def update_feedback_status(
        admin_id: str,
        feedback_id: str,
        status_val: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour le statut d'un commentaire utilisateur."""
        with db_manager.connect() as conn:
            conn.run(
                """
                UPDATE public.user_feedback
                SET status = :status
                WHERE id = :fid::uuid
                """,
                status=status_val,
                fid=feedback_id,
            )

        AdminService.log_audit(
            admin_id=admin_id,
            action="FEEDBACK_STATUS_UPDATE",
            target_type="feedback",
            target_id=feedback_id,
            details={"new_status": status_val},
            ip_address=ip_address,
        )
        return {"success": True, "feedback_id": feedback_id, "status": status_val}

    @staticmethod
    def reply_feedback(
        admin_id: str,
        feedback_id: str,
        reply: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Répond à un commentaire utilisateur et envoie une notification in-app."""
        clean_reply = reply.strip()
        with db_manager.connect() as conn:
            fb_rows = conn.run(
                "SELECT id, user_id, email, subject FROM public.user_feedback WHERE id = :fid::uuid",
                fid=feedback_id
            )
            if not fb_rows:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Commentaire introuvable.")

            target_user_id = fb_rows[0][1]
            subject = fb_rows[0][3] or "votre demande"

            # 1. Enregistrer la réponse
            conn.run(
                """
                UPDATE public.user_feedback
                SET admin_reply = :reply,
                    replied_at = NOW(),
                    replied_by = :admin_id,
                    status = 'resolved'
                WHERE id = :fid::uuid
                """,
                reply=clean_reply,
                admin_id=admin_id,
                fid=feedback_id,
            )

            # 2. Envoyer une notification in-app si utilisateur identifié
            if target_user_id:
                try:
                    conn.run(
                        """
                        INSERT INTO public.notifications (user_id, title, body, type, payload, is_read, created_at)
                        VALUES (:uid, :title, :body, 'feedback_reply', CAST(:payload AS jsonb), false, NOW())
                        """,
                        uid=str(target_user_id),
                        title="Réponse de l'équipe SD CHAT AI",
                        body=clean_reply[:150] + ("..." if len(clean_reply) > 150 else ""),
                        payload=f'{{"feedback_id": "{feedback_id}", "reply": "{clean_reply}"}}',
                    )
                except Exception as notif_err:
                    logger.warning("Erreur création notification in-app pour feedback %s: %s", feedback_id, notif_err)

        AdminService.log_audit(
            admin_id=admin_id,
            action="FEEDBACK_REPLY",
            target_type="feedback",
            target_id=feedback_id,
            details={"reply_length": len(clean_reply)},
            ip_address=ip_address,
        )

        return {
            "success": True,
            "feedback_id": feedback_id,
            "status": "resolved",
            "reply": clean_reply,
            "message": "Réponse enregistrée et transmise à l'utilisateur.",
        }

    # ====================================================================
    # ALERTES SYSTÈME ET SURVEILLANCE
    # ====================================================================

    @staticmethod
    def get_alerts() -> Dict[str, Any]:
        """Calcule dynamiquement les alertes en direct pour la console d'administration."""
        from datetime import datetime, timezone
        from app.ai.gateway import circuit_breaker
        now_dt = datetime.now(timezone.utc)
        alerts: List[AdminAlertItem] = []

        with db_manager.connect() as conn:
            combined = conn.run(
                """
                SELECT
                    (SELECT COUNT(*) FROM public.system_error_logs WHERE created_at >= NOW() - INTERVAL '1 hour'),
                    (SELECT COUNT(*) FROM public.user_feedback WHERE status = 'pending' AND created_at <= NOW() - INTERVAL '24 hours'),
                    (SELECT value FROM public.system_settings WHERE key = 'maintenance_mode' LIMIT 1)
                """
            )
            c_row = combined[0] if combined else [0, 0, None]
            total_err_1h = int(c_row[0] or 0)
            fb_old_count = int(c_row[1] or 0)
            maint_val = c_row[2]

            if total_err_1h >= 5:
                alerts.append(
                    AdminAlertItem(
                        id=f"alert-errors-{int(now_dt.timestamp())}",
                        type="high_errors",
                        priority="critical" if total_err_1h >= 20 else "warning",
                        title=f"Pic d'erreurs système détecté ({total_err_1h} erreurs / 1h)",
                        message=f"{total_err_1h} erreurs enregistrées dans la dernière heure.",
                        details={"error_count": total_err_1h},
                        created_at=now_dt,
                    )
                )

            if fb_old_count > 0:
                alerts.append(
                    AdminAlertItem(
                        id=f"alert-feedback-{int(now_dt.timestamp())}",
                        type="unresolved_feedback",
                        priority="warning",
                        title=f"{fb_old_count} signalement(s) utilisateur en attente depuis > 24h",
                        message="Des utilisateurs attendent une assistance technique sur leurs signalements.",
                        details={"pending_count": fb_old_count},
                        created_at=now_dt,
                    )
                )

            if maint_val:
                import json
                val = maint_val
                if isinstance(val, str):
                    try:
                        val = json.loads(val)
                    except Exception:
                        pass
                if isinstance(val, dict) and val.get("enabled"):
                    alerts.append(
                        AdminAlertItem(
                            id=f"alert-maint-{int(now_dt.timestamp())}",
                            type="maintenance",
                            priority="warning",
                            title="Mode Maintenance Actif",
                            message="L'application est actuellement verrouillée pour les utilisateurs standards.",
                            details=val,
                            created_at=now_dt,
                        )
                    )

            # 4. Alerte Fournisseur IA indisponible
            for p_name in ("gemini", "openai", "anthropic", "xai", "deepseek", "openrouter"):
                cb_state = circuit_breaker.get_state(p_name)
                is_avail = circuit_breaker.is_available(p_name)
                if cb_state == "OPEN" or not is_avail:
                    alerts.append(
                        AdminAlertItem(
                            id=f"alert-gw-{p_name}-{int(now_dt.timestamp())}",
                            type="provider_failing",
                            priority="warning",
                            title=f"Fournisseur IA {p_name.upper()} désactivé ou disjoncté",
                            message=f"Le circuit breaker a isolé {p_name.upper()} ({cb_state}) ou le fournisseur est désactivé.",
                            details={"state": cb_state, "available": is_avail},
                            created_at=now_dt,
                        )
                    )

            # 5. Alerte Utilisateurs bloqués
            blk_rows = conn.run("SELECT COUNT(*) FROM public.profiles WHERE status = 'blocked'")
            blk_count = int(blk_rows[0][0]) if blk_rows else 0
            if blk_count > 0:
                alerts.append(
                    AdminAlertItem(
                        id=f"alert-blocked-{int(now_dt.timestamp())}",
                        type="blocked_users",
                        priority="info",
                        title=f"{blk_count} compte(s) bloqué(s) définitivement",
                        message=f"Il y a actuellement {blk_count} compte(s) utilisateur avec interdiction d'accès.",
                        details={"blocked_count": blk_count},
                        created_at=now_dt,
                    )
                )

            # 6. Alertes Observabilité IA configurables (Taux d'échec, Latence, Coût, Fallbacks)
            try:
                thresholds = AdminService.get_ai_alert_thresholds()
                ai_perf_row = conn.run(
                    """
                    SELECT
                        COUNT(*),
                        COUNT(*) FILTER (WHERE status = 'success'),
                        COUNT(*) FILTER (WHERE status IN ('error', 'failed', 'timeout')),
                        COUNT(*) FILTER (WHERE is_fallback = true),
                        COALESCE(AVG(latency_ms), 0),
                        COALESCE(SUM(estimated_cost_usd), 0)
                    FROM public.ai_request_metrics
                    WHERE created_at >= NOW() - INTERVAL '24 hours'
                    """
                )
                if ai_perf_row and ai_perf_row[0][0] > 0:
                    tot_24h, succ_24h, err_24h, fb_24h, avg_lat_24h, cost_24h = ai_perf_row[0]
                    tot_24h = int(tot_24h)
                    err_rate = round(float(err_24h) / tot_24h * 100.0, 1)
                    fb_rate = round(float(fb_24h) / tot_24h * 100.0, 1)
                    avg_lat = round(float(avg_lat_24h), 0)
                    cost_val = round(float(cost_24h), 2)

                    if err_rate > thresholds.max_failure_rate_pct:
                        alerts.append(
                            AdminAlertItem(
                                id=f"alert-ai-failrate-{int(now_dt.timestamp())}",
                                type="ai_failure_rate_high",
                                priority="critical" if err_rate >= 25.0 else "warning",
                                title=f"Hausse anormale du taux d'échec IA ({err_rate}% > seuil {thresholds.max_failure_rate_pct}%)",
                                message=f"Sur les dernières 24h, {err_24h} requêtes sur {tot_24h} ont échoué.",
                                details={"failure_rate_pct": err_rate, "threshold": thresholds.max_failure_rate_pct, "service": "SD AI Gateway"},
                                created_at=now_dt,
                            )
                        )

                    if avg_lat > thresholds.max_latency_ms:
                        alerts.append(
                            AdminAlertItem(
                                id=f"alert-ai-latency-{int(now_dt.timestamp())}",
                                type="ai_latency_high",
                                priority="warning",
                                title=f"Latence moyenne IA critique ({avg_lat:.0f} ms > seuil {thresholds.max_latency_ms} ms)",
                                message="La latence moyenne des réponses du moteur IA dépasse le seuil configuré.",
                                details={"avg_latency_ms": avg_lat, "threshold": thresholds.max_latency_ms, "service": "SD AI Gateway"},
                                created_at=now_dt,
                            )
                        )

                    if cost_val > thresholds.max_daily_cost_usd:
                        alerts.append(
                            AdminAlertItem(
                                id=f"alert-ai-cost-{int(now_dt.timestamp())}",
                                type="ai_cost_high",
                                priority="warning",
                                title=f"Consommation budgétaire IA élevée ({cost_val:.2f} $ > seuil {thresholds.max_daily_cost_usd:.2f} $)",
                                message="Le coût d'inférence cumulé sur les dernières 24 heures dépasse le plafond d'alerte.",
                                details={"cost_usd": cost_val, "threshold": thresholds.max_daily_cost_usd, "service": "SD AI Gateway"},
                                created_at=now_dt,
                            )
                        )

                    if fb_rate > thresholds.max_fallback_rate_pct:
                        alerts.append(
                            AdminAlertItem(
                                id=f"alert-ai-fallback-{int(now_dt.timestamp())}",
                                type="ai_fallback_rate_high",
                                priority="warning",
                                title=f"Basculement de secours (fallback) trop fréquent ({fb_rate}% > seuil {thresholds.max_fallback_rate_pct}%)",
                                message="Le moteur a dû recourir anormalement aux modèles secondaires de secours.",
                                details={"fallback_rate_pct": fb_rate, "threshold": thresholds.max_fallback_rate_pct, "service": "SD AI Gateway"},
                                created_at=now_dt,
                            )
                        )
            except Exception as e:
                logger.debug("Erreur vérification alertes IA: %s", e)

        return {
            "alerts": alerts,
            "total_unread": len(alerts),
        }

    @staticmethod
    def get_ai_alert_thresholds() -> AiObservabilityThresholds:
        """Récupère les seuils configurables d'observabilité et d'alerte IA."""
        with db_manager.connect() as conn:
            row = conn.run("SELECT value FROM public.system_settings WHERE key = 'ai_observability_thresholds' LIMIT 1")
            if row and row[0][0]:
                import json
                val = row[0][0]
                if isinstance(val, str):
                    try:
                        val = json.loads(val)
                    except Exception:
                        pass
                if isinstance(val, dict):
                    return AiObservabilityThresholds(**val)
        return AiObservabilityThresholds()

    @staticmethod
    def update_ai_alert_thresholds(
        thresholds: AiObservabilityThresholds,
        admin_id: str,
        ip_address: Optional[str] = None
    ) -> AiObservabilityThresholds:
        """Met à jour les seuils d'alertes IA dans la base avec traçabilité dans le journal d'audit."""
        import json
        now_dt = datetime.now(timezone.utc)
        payload = {
            "max_failure_rate_pct": thresholds.max_failure_rate_pct,
            "max_latency_ms": thresholds.max_latency_ms,
            "max_daily_cost_usd": thresholds.max_daily_cost_usd,
            "max_fallback_rate_pct": thresholds.max_fallback_rate_pct,
            "updated_at": now_dt.isoformat(),
        }
        with db_manager.connect() as conn:
            conn.run(
                """
                INSERT INTO public.system_settings (key, value, updated_at)
                VALUES ('ai_observability_thresholds', CAST(:val AS jsonb), NOW())
                ON CONFLICT (key) DO UPDATE SET
                    value = EXCLUDED.value,
                    updated_at = NOW()
                """,
                val=json.dumps(payload),
            )
            AdminService.log_audit(
                admin_id=admin_id,
                action="UPDATE_AI_ALERT_THRESHOLDS",
                target_type="ai_gateway",
                target_id="ai_observability_thresholds",
                details=payload,
                ip_address=ip_address,
                conn=conn,
            )
        return AiObservabilityThresholds(**payload)


    # ====================================================================
    # PARAMÈTRES SYSTÈME (MAINTENANCE, INSCRIPTIONS, VERSIONS, ANNONCE)
    # ====================================================================

    @staticmethod
    def get_settings() -> Dict[str, Any]:
        """Récupère l'ensemble des paramètres système."""
        import json
        settings_dict = {}
        with db_manager.connect() as conn:
            rows = conn.run("SELECT key, value, updated_at, updated_by FROM public.system_settings")
            for r in rows:
                k, v, u_at, u_by = r
                if isinstance(v, str):
                    try:
                        v = json.loads(v)
                    except Exception:
                        pass
                settings_dict[k] = {
                    "value": v,
                    "updated_at": u_at.isoformat() if u_at else None,
                    "updated_by": u_by,
                }
        return {"settings": settings_dict}

    @staticmethod
    def update_setting(
        admin_id: str,
        key: str,
        value: Dict[str, Any],
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour un paramètre système avec journalisation d'audit."""
        import json
        val_json = json.dumps(value)
        with db_manager.connect() as conn:
            conn.run(
                """
                INSERT INTO public.system_settings (key, value, updated_at, updated_by)
                VALUES (:key, CAST(:val AS jsonb), NOW(), :admin_id)
                ON CONFLICT (key) DO UPDATE SET
                    value = CAST(EXCLUDED.value AS jsonb),
                    updated_at = NOW(),
                    updated_by = EXCLUDED.updated_by
                """,
                key=key,
                val=val_json,
                admin_id=admin_id,
            )

            AdminService.log_audit(
                admin_id=admin_id,
                action="SYSTEM_SETTING_UPDATE",
                target_type="settings",
                target_id=key,
                details={"key": key, "new_value": value},
                ip_address=ip_address,
                conn=conn,
            )

        return {"success": True, "key": key, "value": value}

    # ====================================================================
    # GESTION DES OFFRES & PLANS (FREE, PREMIUM, VIP, BLACK)
    # ====================================================================

    @staticmethod
    def update_plan(
        admin_id: str,
        plan_id: str,
        price_monthly_cents: Optional[int] = None,
        ai_queries_limit: Optional[int] = None,
        ocr_pages_limit: Optional[int] = None,
        is_active: Optional[bool] = None,
        features: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour les limites ou le prix d'un plan officiel SD CHAT AI."""
        import json
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, name FROM public.plans WHERE id = :pid", pid=plan_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Plan '{plan_id}' introuvable.")

            updates = []
            params: Dict[str, Any] = {"pid": plan_id}

            if price_monthly_cents is not None:
                updates.append("price_monthly_cents = :price")
                params["price"] = price_monthly_cents
            if ai_queries_limit is not None:
                updates.append("ai_queries_limit = :queries")
                params["queries"] = ai_queries_limit
            if ocr_pages_limit is not None:
                updates.append("ocr_pages_limit = :ocr")
                params["ocr"] = ocr_pages_limit
            if is_active is not None:
                updates.append("is_active = :active")
                params["active"] = is_active
            if features is not None:
                updates.append("features = CAST(:feats AS jsonb)")
                params["feats"] = json.dumps(features)

            if updates:
                set_sql = ", ".join(updates)
                conn.run(f"UPDATE public.plans SET {set_sql} WHERE id = :pid", **params)

            AdminService.log_audit(
                admin_id=admin_id,
                action="PLAN_UPDATE",
                target_type="plan",
                target_id=plan_id,
                details=params,
                ip_address=ip_address,
                conn=conn,
            )

        return {"success": True, "plan_id": plan_id, "updated_fields": list(params.keys())}

    # ====================================================================
    # MISSION 07 — ÉQUIPE & GESTION DES RÔLES ADMINISTRATIFS (RBAC)
    # ====================================================================

    @staticmethod
    def get_team_members(current_admin_id: str, current_admin_role: str) -> AdminTeamListResponse:
        """
        Récupère la liste des membres du personnel administratif (owner, admin, support, analyst).
        """
        with db_manager.connect() as conn:
            rows = conn.run(
                """
                SELECT p.id, p.email, p.full_name, p.role, p.tier, p.is_suspended, p.created_at, p.last_active_at, c.is_super_admin
                FROM public.profiles p
                LEFT JOIN public.admin_credentials c ON c.id = p.id
                WHERE p.role IN ('owner', 'admin', 'support', 'analyst')
                   OR c.is_super_admin = true
                ORDER BY 
                    CASE p.role 
                        WHEN 'owner' THEN 1 
                        WHEN 'admin' THEN 2 
                        WHEN 'support' THEN 3 
                        WHEN 'analyst' THEN 4 
                        ELSE 5 
                    END ASC,
                    p.created_at ASC
                """
            )

        members: List[AdminTeamMemberItem] = []
        for r in rows:
            uid, uemail, uname, urole, utier, is_susp, c_at, act_at, is_super = r
            eff_role = urole
            if is_super and urole in ('admin', 'owner', None):
                eff_role = 'owner'
            members.append(
                AdminTeamMemberItem(
                    id=str(uid),
                    email=str(uemail),
                    full_name=uname,
                    role=eff_role or 'admin',
                    tier=utier or 'free',
                    is_suspended=bool(is_susp),
                    created_at=c_at,
                    last_active_at=act_at,
                )
            )

        return AdminTeamListResponse(
            members=members,
            total_count=len(members),
            current_user_role=current_admin_role,
        )

    @staticmethod
    def assign_or_update_role(
        actor_admin_id: str,
        actor_role: str,
        payload: AssignRoleRequest,
        ip_address: Optional[str] = None,
    ) -> AssignRoleResponse:
        """
        Attribue ou modifie le rôle d'un membre de l'équipe (owner, admin, support, analyst, user).
        - Réservé exclusivement au propriétaire SD ('owner').
        - Empêche l'auto-attribution / auto-rétrogradation de privilèges.
        - Empêche la rétrogradation ou suppression du DERNIER propriétaire SD.
        - Enregistre une trace d'audit détaillée avec justification.
        """
        if actor_role != 'owner':
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Seul le Propriétaire SD officiel peut attribuer ou révoquer des rôles administratifs.",
            )

        new_role = payload.role.strip().lower()
        if new_role not in ('owner', 'admin', 'support', 'analyst', 'user'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Rôle '{payload.role}' invalide. Rôles acceptés: owner, admin, support, analyst, user.",
            )

        with db_manager.connect() as conn:
            # 1. Résolution de l'utilisateur cible
            if payload.user_id:
                user_rows = conn.run(
                    "SELECT id, email, full_name, role FROM public.profiles WHERE id = :uid",
                    uid=payload.user_id.strip(),
                )
            elif payload.email:
                user_rows = conn.run(
                    "SELECT id, email, full_name, role FROM public.profiles WHERE LOWER(email) = :email",
                    email=payload.email.strip().lower(),
                )
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Vous devez spécifier soit 'user_id' soit 'email' pour attribuer un rôle.",
                )

            if not user_rows:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Utilisateur introuvable dans le système.",
                )

            target_uid, target_email, target_name, prev_role = user_rows[0]
            target_uid = str(target_uid)
            prev_role = prev_role or 'user'

            # 2. Protection contre l'auto-attribution / auto-modification
            if target_uid == actor_admin_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Impossible de modifier son propre rôle administratif (auto-attribution ou auto-rétrogradation interdite).",
                )

            # 3. Protection du DERNIER propriétaire SD
            if prev_role == 'owner' and new_role != 'owner':
                owner_cnt = conn.run("SELECT COUNT(*) FROM public.profiles WHERE role = 'owner'")
                total_owners = owner_cnt[0][0] if owner_cnt else 0
                if total_owners <= 1:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Action interdite : impossible de rétrograder ou révoquer le dernier Propriétaire SD.",
                    )

            # 4. Mise à jour du rôle dans public.profiles
            conn.run(
                "UPDATE public.profiles SET role = :new_role, updated_at = NOW() WHERE id = :uid",
                new_role=new_role,
                uid=target_uid,
            )

            # 5. Mise à jour cohérente de public.admin_credentials selon le nouveau rôle
            if new_role == 'owner':
                conn.run(
                    """
                    INSERT INTO public.admin_credentials (id, email, password_hash, is_super_admin, created_at, updated_at)
                    VALUES (:uid, :email, 'managed_by_owner', true, NOW(), NOW())
                    ON CONFLICT (id) DO UPDATE SET is_super_admin = true, updated_at = NOW()
                    """,
                    uid=target_uid,
                    email=target_email,
                )
            elif new_role in ('admin', 'support', 'analyst'):
                conn.run(
                    "UPDATE public.admin_credentials SET is_super_admin = false, updated_at = NOW() WHERE id = :uid",
                    uid=target_uid,
                )
            elif new_role == 'user':
                conn.run("DELETE FROM public.admin_credentials WHERE id = :uid", uid=target_uid)

            # 6. Journal d'audit strict
            AdminService.log_audit(
                admin_id=actor_admin_id,
                action="ADMIN_ROLE_UPDATED",
                target_type="profile",
                target_id=target_uid,
                details={
                    "actor_role": actor_role,
                    "target_email": target_email,
                    "target_name": target_name,
                    "previous_role": prev_role,
                    "new_role": new_role,
                    "comment": payload.comment,
                },
                ip_address=ip_address,
                conn=conn,
            )

        # Invalidation du cache de session pour propagation instantanée
        invalidate_user_profile_cache(target_uid)

        return AssignRoleResponse(
            success=True,
            user_id=target_uid,
            email=target_email,
            previous_role=prev_role,
            new_role=new_role,
            message=f"Le rôle de {target_email} a été mis à jour de '{prev_role}' vers '{new_role}'.",
        )

    @staticmethod
    def revoke_role(
        actor_admin_id: str,
        actor_role: str,
        target_user_id: str,
        comment: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> AssignRoleResponse:
        """Révocation complète des privilèges administratifs d'un utilisateur."""
        payload = AssignRoleRequest(
            user_id=target_user_id,
            role="user",
            comment=comment or "Révocation des privilèges administratifs",
        )
        return AdminService.assign_or_update_role(
            actor_admin_id=actor_admin_id,
            actor_role=actor_role,
            payload=payload,
            ip_address=ip_address,
        )

    # ====================================================================
    # MISSION 07 — PROTOCOLE D'ACCÈS EXCEPTIONNEL AUX CONVERSATIONS (CONFIDENTIALITÉ)
    # ====================================================================

    @staticmethod
    def request_exceptional_conversation_access(
        actor_admin_id: str,
        actor_role: str,
        payload: ExceptionalConversationAccessRequest,
        ip_address: Optional[str] = None,
    ) -> ExceptionalConversationAccessResponse:
        """
        Protocole hautement sécurisé d'accès exceptionnel et justifié à une conversation
        dans le cadre strict d'un signalement, bug ou demande de support.
        - ZÉRO affichage libre ou exploration passive de conversations privées.
        - Justification obligatoire (min 15 caractères).
        - Code de confirmation explicite 'CONFIRMER_ACCES_EXCEPTIONNEL'.
        - Enregistrement immédiat dans la piste d'audit immuable.
        - Pas de logs du contenu des messages dans les journaux applicatifs.
        """
        CONFIRMATION_REQUIRED = "CONFIRMER_ACCES_EXCEPTIONNEL"
        if payload.confirmation_code.strip() != CONFIRMATION_REQUIRED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Code de confirmation invalide. Veuillez saisir exactement '{CONFIRMATION_REQUIRED}'.",
            )

        if len(payload.justification.strip()) < 15:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Une justification explicite d'au moins 15 caractères est obligatoirement requise.",
            )

        if actor_role not in ('owner', 'admin', 'support'):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès interdit. Seuls le propriétaire, l'administrateur ou le support peuvent demander un accès exceptionnel.",
            )

        grant_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        with db_manager.connect() as conn:
            # 1. Vérification que la conversation existe et appartient à l'utilisateur
            conv_rows = conn.run(
                """
                SELECT id, title, user_id, created_at
                FROM public.chat_conversations
                WHERE id = :cid AND user_id = :uid
                """,
                cid=payload.conversation_id.strip(),
                uid=payload.user_id.strip(),
            )
            if not conv_rows:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Conversation introuvable ou non associée à cet utilisateur.",
                )

            c_id, c_title, c_uid, c_created = conv_rows[0]

            # 2. Récupération des messages
            msg_rows = conn.run(
                """
                SELECT id, role, content, model, tokens_used, created_at
                FROM public.chat_messages
                WHERE conversation_id = :cid
                ORDER BY created_at ASC
                """,
                cid=c_id,
            )

            messages_list = []
            for m in msg_rows:
                messages_list.append({
                    "id": str(m[0]),
                    "role": m[1],
                    "content": m[2],
                    "model": m[3],
                    "tokens_used": m[4] or 0,
                    "created_at": m[5].isoformat() if m[5] else None,
                })

            # 3. Journal d'audit strict et immuable
            AdminService.log_audit(
                admin_id=actor_admin_id,
                action="EXCEPTIONAL_CONVERSATION_ACCESS",
                target_type="conversation",
                target_id=str(c_id),
                details={
                    "actor_role": actor_role,
                    "target_user_id": payload.user_id,
                    "ticket_or_incident_id": payload.ticket_or_incident_id,
                    "justification": payload.justification,
                    "grant_id": grant_id,
                    "messages_count": len(messages_list),
                },
                ip_address=ip_address,
                conn=conn,
            )

        return ExceptionalConversationAccessResponse(
            conversation_id=str(c_id),
            user_id=str(c_uid),
            title=c_title or "Conversation",
            created_at=c_created,
            messages_count=len(messages_list),
            messages=messages_list,
            access_grant_id=grant_id,
            granted_at=now,
            justification=payload.justification,
        )

