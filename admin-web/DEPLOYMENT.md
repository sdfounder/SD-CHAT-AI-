# SD CHAT AI ADMIN — GUIDE DE DÉPLOIEMENT & HÉBERGEMENT PRIVÉ SÉCURISÉ

Ce document décrit l'architecture et les procédures officielles pour déployer la console d'administration **SD CHAT AI ADMIN** en production de manière privée, isolée et sécurisée.

---

## 1. Deux Modes d'Hébergement Pris en Charge

Le dashboard est conçu de manière universelle (`isSameOriginBackend`) pour s'adapter automatiquement selon l'architecture d'hébergement choisie :

### Mode A : Hébergement Intégré (Recommandé pour un déploiement unifié)
- **Principe** : La console SPA est directement servie par le backend FastAPI sous la route `/admin` via [`backend/app/static/admin/index.html`](file:///home/sekoudiaby433/SD-CHAT-AI/backend/app/static/admin/index.html).
- **Avantages** : Zéro problème de CORS (appels relatifs `/api/v1/admin/*`), zéro configuration de domaine tiers, sessions synchronisées avec l'API, SSL natif géré par le reverse proxy.
- **Accès** : `https://api.sd-chat.ai/admin` ou `https://sd-chat-ai-backend.onrender.com/admin`.

### Mode B : Hébergement Découplé Privé (Firebase Hosting / Cloudflare Pages)
- **Principe** : La console statique est hébergée sur un CDN isolé via le dossier [`admin-web/public/`](file:///home/sekoudiaby433/SD-CHAT-AI/admin-web/public/).
- **Configuration pré-intégrée** :
  - [`admin-web/firebase.json`](file:///home/sekoudiaby433/SD-CHAT-AI/admin-web/firebase.json) (`"hosting": { "site": "sd-chat-admin", "public": "public" }`).
  - [`admin-web/.firebaserc`](file:///home/sekoudiaby433/SD-CHAT-AI/admin-web/.firebaserc) (`"projects": { "default": "sd-ai-5f643" }`).
  - Détection automatique de `DEFAULT_BACKEND_URL` (`https://sd-chat-ai-backend.onrender.com`) ou surcharge via `localStorage.getItem('sd_backend_url')`.
- **Séparation stricte des environnements** : Voir la section **Procédure Preview** ci-dessous pour les tests isolés, et la section **PRODUCTION — AUTORISATION EXPLICITE REQUISE** pour toute mise en ligne.

---

## 2. Procédure Preview — Firebase Hosting Preview Channels

Pour valider des modifications sur l'interface d'administration sans toucher au site live, utiliser exclusivement un **Firebase Hosting Preview Channel** (URL temporaire isolée, expiration par défaut de `7d`, maximum `30d` via `--expires`).

- **Vérification de configuration** :
  - [`admin-web/firebase.json`](file:///home/sekoudiaby433/SD-CHAT-AI/admin-web/firebase.json) déclare un site Hosting unique `"site": "sd-chat-admin"`.
  - La CLI Firebase accepte `firebase hosting:channel:deploy [options] [channelId]` avec `--only <target1,target2...>` (sans préfixe `hosting:`).
- **Commande Preview** :
  ```bash
  cd /home/sekoudiaby433/SD-CHAT-AI/admin-web
  firebase hosting:channel:deploy <channel-id> --only sd-chat-admin
  ```
- Exemple de `<channel-id>` : `preview-sd-id` (génère une URL de prévisualisation dédiée sans modifier la Production).

---

## PRODUCTION — AUTORISATION EXPLICITE REQUISE

> **AVERTISSEMENT** : **Aucune publication Production sans validation explicite du fondateur.**

La commande `firebase deploy --only hosting:sd-chat-admin` publie directement sur le site Hosting ciblé (`sd-chat-admin`, canal live `https://sd-chat-admin.web.app`) et **peut donc affecter la Production**. Elle ne doit jamais être exécutée dans le cadre d'un test ou d'une prévisualisation.

- **Commande de déploiement Production (réservée après accord explicite du fondateur)** :
  ```bash
  cd /home/sekoudiaby433/SD-CHAT-AI/admin-web
  firebase deploy --only hosting:sd-chat-admin
  ```

---

## 3. Variables d'Environnement de Production Requises

Pour garantir l'étanchéité absolue de l'administration sur le serveur backend :

| Variable | Description | Requis |
| :--- | :--- | :--- |
| `ENVIRONMENT` | `production` (désactive Swagger `/docs` et active le HSTS strict) | **Oui** |
| `SUPABASE_JWT_SECRET` | Secret cryptographique officiel Supabase SD-DEV (34 caractères) | **Oui** |
| `CORS_ORIGINS` | Liste des origines autorisées (ex: `https://sd-chat-admin.web.app`) | **Oui** |
| `ADMIN_SECRET_FILE` | Chemin du fichier secret de secours (`/home/.../.sd_admin_secret.txt`) | Optionnel |

---

## 4. Bonnes Pratiques de Sécurité & Durcissement (Hardening)

1. **Restriction d'Accès Réseau (WAF / Cloudflare)** :
   - Placer le domaine ou sous-domaine d'administration derrière Cloudflare Zero Trust / Cloudflare Access.
   - Activer une règle d'IP Whitelisting pour restreindre l'accès à l'IP fixe du créateur ou à un VPN d'équipe.
2. **Authentification Forte** :
   - L'authentification utilise exclusivement l'Email officiel et mot de passe fort avec hachage PostgreSQL pgcrypto (bcrypt).
   - Authentification Google OAuth désactivée sur la console admin (réservée à l'application mobile).
3. **Audit & Surveillance Continue** :
   - 100% des actions sensibles (ajustement de quotas, changement de rôle, bannissement, accès exceptionnel) sont enregistrées de façon immuable dans `public.admin_audit_logs`.
   - Surveillance en direct via les tables `public.ai_request_metrics` et `public.system_error_logs`.
