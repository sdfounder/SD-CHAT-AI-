-- ====================================================================
-- SD CHAT AI — MIGRATION 02 : LIAISON IDENTITÉ CENTRALE SD ID (SD-DEV)
-- Description : Ajoute la correspondance immuable sd_id_sub sur public.profiles
--               sans modifier ni supprimer aucune donnée existante.
-- Base cible  : SD-DEV (ryvmacsmfvllhgbqbnkb)
-- Réversible  : Oui (voir section ROLLBACK en fin de fichier).
-- ====================================================================

ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS sd_id_sub TEXT,
    ADD COLUMN IF NOT EXISTS sd_id_code TEXT,
    ADD COLUMN IF NOT EXISTS sd_id_linked_at TIMESTAMPTZ;

CREATE UNIQUE INDEX IF NOT EXISTS idx_profiles_sd_id_sub
    ON public.profiles (sd_id_sub)
    WHERE sd_id_sub IS NOT NULL;

COMMENT ON COLUMN public.profiles.sd_id_sub IS
    'Identifiant sujet immuable (claim sub) émis par SD ID (SD-ACCOUNT). Ne jamais lier par email uniquement.';

-- ====================================================================
-- DÉSACTIVATION NON DESTRUCTIVE (RECOMMANDÉE EN PRODUCTION/PREVIEW) :
-- Ne jamais exécuter DROP COLUMN si des utilisateurs ont déjà lié leur sd_id_sub.
-- Désactiver uniquement le client OAuth :
--   UPDATE public.oauth_clients SET is_active = false WHERE client_id = 'sd_chat_ai';
--
-- ROLLBACK STRUCTUREL (UNIQUEMENT avant toute donnée sd_id_sub renseignée) :
-- DROP INDEX IF EXISTS public.idx_profiles_sd_id_sub;
-- ALTER TABLE public.profiles
--     DROP COLUMN IF EXISTS sd_id_linked_at,
--     DROP COLUMN IF EXISTS sd_id_code,
--     DROP COLUMN IF EXISTS sd_id_sub;
-- ====================================================================
