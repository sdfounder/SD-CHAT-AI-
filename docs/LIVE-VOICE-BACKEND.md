# SD CHAT AI — Live Voice Backend (Documentation Technique)

## 1. Vue d'ensemble
Le module `backend/app/ai/voice/` fournit un proxy WebSocket bidirectionnel sécurisé sur `/api/v1/voice/live` reliant l'application Flutter (à venir) à l'API **Google Gemini Live (`BidiGenerateContent` v1beta)**.

- **Confinement des secrets** : `GEMINI_API_KEY` reste strictement sur le backend FastAPI et est transmise via l'en-tête HTTP `x-goog-api-key` lors du handshake WebSocket sortant.
- **Modèle Live par défaut** : `gemini-2.5-flash-native-audio-preview-12-2025` (voix `Puck`, configurable dans `VoiceSettings`).

## 2. Variables d'environnement requises
Dans `backend/.env` (ne jamais commiter ni exposer) :
- `GEMINI_API_KEY` : clé API Google Gemini valide.
- `SUPABASE_URL` / `SUPABASE_JWT_SECRET` : validation JWT pour le handshake WebSocket client.

## 3. Formats Audio officiels (Gemini Live API)
- **Entrée (Client → Backend → Gemini)** : PCM brut 16-bit, **16 000 Hz** (`audio/pcm;rate=16000`), mono, little-endian, encodé en Base64 (ou frame binaire brute <= `65 536` octets / chunk).
- **Sortie (Gemini → Backend → Client)** : PCM brut 16-bit, **24 000 Hz** (`audio/pcm;rate=24000`), mono, little-endian, transmis dans `audio_chunk.payload.data` (Base64).

## 4. Protocole WebSocket SD CHAT AI (`/api/v1/voice/live`)
### Client → Backend
- `start` / `config` : `{"language": "fr", "conversation_id": "..."}`
- `audio_chunk` / `audio` (ou frame binaire) : `{"data": "<base64_pcm_16khz>"}`
- `mute` / `unmute` : `{"muted": true|false}`
- `interrupt` : interruption manuelle de la réponse en cours (`barge-in`)
- `ping` : keepalive
- `end_session` : fermeture explicite

### Backend → Client
- `session_ready`, `status`, `quota`, `listening`, `speaking`
- `transcript_partial`, `transcript_final` (utilisateur), `assistant_transcript` (IA)
- `audio_chunk` (`data` Base64 PCM 24 kHz)
- `interrupted` (client doit vider sa file de lecture audio)
- `pong`, `error`, `session_end`

## 5. Limites, Quotas & Coûts à vérifier
- **1 session active max par utilisateur** (`VoiceSessionManager`), timeout d'inactivité `45 s`, files d'attente bornées (`outbound_queue_maxsize: 64`).
- **Quotas provisoires en mémoire** (`free`: `120 s/j`, `premium`: `900 s/j`, `vip`: `2700 s/j`, `black`: `7200 s/j`) ; non persistés en base avant validation d'une migration Supabase dédiée.
- **Coûts** : Les appels Gemini Live facturant l'audio temps réel, **aucun test réseau réel facturable** ne doit être exécuté sans autorisation explicite.

## 6. Procédure de test mocké (0 coût)
```bash
cd /home/sekoudiaby433/SD-CHAT-AI/backend
PYTHONPATH=. /home/sekoudiaby433/SD-CHAT-AI/backend/venv/bin/pytest -v tests/test_voice_live_provider_mission22.py
```
