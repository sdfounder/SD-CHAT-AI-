import logging
import time
import threading
import urllib.parse
import socket
import ssl
from contextlib import contextmanager
from typing import Optional
import pg8000.native
from fastapi import HTTPException
from app.core.config import settings

logger = logging.getLogger(__name__)


class TransactionCommitError(RuntimeError):
    """Erreur explicite levée lorsque le COMMIT final échoue ou devient indéterminé."""

    def __init__(self, message: str, outcome_unknown: bool = False):
        super().__init__(message)
        self.outcome_unknown = outcome_unknown


class NestedTransactionError(RuntimeError):
    """Erreur explicite levée lorsqu'une opération SAVEPOINT échoue et compromet la transaction."""

    def __init__(
        self,
        message: str,
        initial_error: Optional[Exception] = None,
        cleanup_error: Optional[Exception] = None,
    ):
        super().__init__(message)
        self.initial_error = initial_error
        self.cleanup_error = cleanup_error


def _is_network_or_transport_error(err: Exception) -> bool:
    """Détermine si l'erreur COMMIT relève d'une perte réseau/transport rendant l'issue incertaine."""
    msg = str(err).lower()
    if "in failed transaction block" in msg:
        return False
    if isinstance(err, (OSError, ConnectionError, TimeoutError, pg8000.exceptions.InterfaceError)):
        return True
    cause = getattr(err, "__cause__", None) or getattr(err, "__context__", None)
    if cause is not None and isinstance(cause, (OSError, ConnectionError, TimeoutError)):
        return True
    return any(tok in msg for tok in ("network", "socket", "connection", "timeout", "broken pipe", "eof", "reset"))


class DatabaseConnectionManager:
    """Gestionnaire de connexion directe PostgreSQL (Supabase SD-DEV Pooler) avec cache de connexion réutilisable."""

    def __init__(self):
        self._lock = threading.RLock()

        self._conn = None
        self._last_used = 0.0
        self._depth = 0
        self._tainted_error: Optional[Exception] = None
        self._refresh_config()

    def _refresh_config(self):
        if not settings.database_url:
            self._user = ""
            self._password = ""
            self._host = ""
            self._port = 5432
            self._database = "postgres"
            return
        parsed = urllib.parse.urlparse(settings.database_url)
        self._user = urllib.parse.unquote(parsed.username or "")
        self._password = urllib.parse.unquote(parsed.password or "")
        self._host = parsed.hostname or ""
        self._port = parsed.port or 5432
        self._database = parsed.path.lstrip("/") or "postgres"

    def _create_connection(self) -> pg8000.native.Connection:
        """Ouvre une nouvelle connexion vers le pooler PostgreSQL avec vérification TLS stricte."""
        self._refresh_config()
        if not self._host or not self._user or not self._password:
            raise RuntimeError("Configuration DATABASE_URL manquante ou incomplète.")

        if settings.database_ssl_ca_file:
            import os
            if not os.path.isfile(settings.database_ssl_ca_file):
                raise RuntimeError(
                    f"Certificat CA PostgreSQL introuvable : {settings.database_ssl_ca_file}"
                )
            ctx = ssl.create_default_context(cafile=settings.database_ssl_ca_file)
        elif settings.database_ssl_ca_pem:
            pem_data = settings.database_ssl_ca_pem.replace("\\n", "\n")
            ctx = ssl.create_default_context(cadata=pem_data)
        else:
            ctx = ssl.create_default_context()
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED

        last_err = None
        for attempt in range(3):
            try:
                return pg8000.native.Connection(
                    user=self._user,
                    password=self._password,
                    host=self._host,
                    port=self._port,
                    database=self._database,
                    ssl_context=ctx,
                    timeout=45,
                )
            except Exception as e:
                last_err = e
                time.sleep(0.5)
        raise last_err

    def get_connection(self) -> pg8000.native.Connection:
        """Fournit une connexion neuve isolée."""
        return self._create_connection()

    @contextmanager
    def connect(self):
        """Context manager qui réutilise la connexion active avec verrouillage de transaction PgBouncer et robustesse."""
        with self._lock:
            now = time.time()
            # Si la connexion a été inactive plus de 45 secondes, vérifier sa vivacité hors transaction
            if self._conn is not None and self._depth == 0:
                if now - self._last_used > 45:
                    try:
                        self._conn.run("SELECT 1")
                    except Exception:
                        try:
                            self._conn.close()
                        except Exception:
                            pass
                        self._conn = None

            if self._conn is None:
                self._conn = self._create_connection()
                self._depth = 0

            # Verrouiller le backend Supavisor/PgBouncer via BEGIN au niveau racine pour éviter les collisions de requêtes préparées
            is_root = (self._depth == 0)
            sp_name = None
            if is_root:
                self._tainted_error = None
                try:
                    self._conn.run("BEGIN")
                except Exception as b_err:
                    logger.debug("Échec BEGIN initial (%s), réouverture connexion...", b_err)
                    self._close_and_reset_connection()
                    self._conn = self._create_connection()
                    self._conn.run("BEGIN")
            else:
                sp_name = f"sd_sp_{self._depth}"
                try:
                    self._conn.run(f"SAVEPOINT {sp_name}")
                except Exception as sp_create_err:
                    self._tainted_error = sp_create_err
                    logger.error(
                        "Échec création SAVEPOINT %s (%s) : transaction racine invalidée.",
                        sp_name,
                        sp_create_err,
                    )
                    raise NestedTransactionError(
                        f"Échec création SAVEPOINT {sp_name} : {sp_create_err}",
                        initial_error=sp_create_err,
                        cleanup_error=None,
                    ) from sp_create_err

            self._depth += 1
            self._last_used = time.time()

            try:
                yield self._conn
            except HTTPException as http_err:
                self._depth -= 1
                if self._depth == 0 and self._conn is not None:
                    try:
                        self._conn.run("ROLLBACK")
                    except Exception as rb_err:
                        logger.warning("Échec ROLLBACK après HTTPException (%s), fermeture connexion", rb_err)
                        self._close_and_reset_connection()
                    else:
                        if self._tainted_error is not None:
                            self._close_and_reset_connection()
                    self._tainted_error = None
                elif self._depth > 0 and self._conn is not None and sp_name is not None:
                    self._rollback_nested_savepoint(sp_name, initial_error=http_err)
                raise
            except Exception as e:
                self._depth -= 1
                logger.warning("Erreur connexion active (%s), rollback et reinitialisation...", e)
                if self._depth == 0 and self._conn is not None:
                    try:
                        self._conn.run("ROLLBACK")
                    except Exception:
                        pass
                    self._close_and_reset_connection()
                    self._tainted_error = None
                elif self._depth > 0 and self._conn is not None and sp_name is not None:
                    self._rollback_nested_savepoint(sp_name, initial_error=e)
                raise
            else:
                self._depth -= 1
                if self._depth == 0 and self._conn is not None:
                    if self._tainted_error is not None:
                        tainted = self._tainted_error
                        self._tainted_error = None
                        try:
                            self._conn.run("ROLLBACK")
                        except Exception:
                            pass
                        self._close_and_reset_connection()
                        raise NestedTransactionError(
                            f"Transaction racine annulée suite à une erreur imbriquée non récupérable : {tainted}",
                            initial_error=tainted,
                            cleanup_error=None,
                        ) from tainted
                    try:
                        self._conn.run("COMMIT")
                    except Exception as c_err:
                        outcome_unknown = _is_network_or_transport_error(c_err)
                        self._close_and_reset_connection()
                        if outcome_unknown:
                            logger.error(
                                "Échec COMMIT par perte réseau/transport (%s) : résultat de la transaction indéterminé.",
                                c_err,
                            )
                            raise TransactionCommitError(
                                f"Échec COMMIT (perte réseau/transport) : résultat de la transaction indéterminé ({c_err}).",
                                outcome_unknown=True,
                            ) from c_err
                        logger.error("Échec COMMIT confirmé par le serveur (%s).", c_err)
                        raise TransactionCommitError(
                            f"Échec COMMIT confirmé : transaction non validée ({c_err}).",
                            outcome_unknown=False,
                        ) from c_err
                elif self._depth > 0 and self._conn is not None and sp_name is not None:
                    try:
                        self._conn.run(f"RELEASE SAVEPOINT {sp_name}")
                    except Exception as rel_err:
                        self._tainted_error = rel_err
                        logger.error(
                            "Échec RELEASE SAVEPOINT %s (%s) : transaction racine invalidée.",
                            sp_name,
                            rel_err,
                        )
                        raise NestedTransactionError(
                            f"Échec RELEASE SAVEPOINT {sp_name} : {rel_err}",
                            initial_error=None,
                            cleanup_error=rel_err,
                        ) from rel_err

    def _close_and_reset_connection(self) -> None:
        """Ferme proprement la connexion active et réinitialise le cache interne."""
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def _rollback_nested_savepoint(self, sp_name: str, initial_error: Exception) -> None:
        """Annule le SAVEPOINT imbriqué ; si le nettoyage échoue, invalide la transaction racine."""
        try:
            self._conn.run(f"ROLLBACK TO SAVEPOINT {sp_name}")
            self._conn.run(f"RELEASE SAVEPOINT {sp_name}")
        except Exception as sp_err:
            self._tainted_error = sp_err
            logger.error(
                "Échec nettoyage SAVEPOINT %s (%s) après erreur initiale (%s) : transaction racine invalidée.",
                sp_name,
                sp_err,
                initial_error,
            )
            raise NestedTransactionError(
                f"Échec nettoyage SAVEPOINT {sp_name} ({sp_err}) après erreur initiale ({initial_error}).",
                initial_error=initial_error,
                cleanup_error=sp_err,
            ) from initial_error


db_manager = DatabaseConnectionManager()
