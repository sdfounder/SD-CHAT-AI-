# SD CHAT AI — Live Voice Mobile Engine (Mission 2.3)

## Architecture

Le moteur vocal mobile Live Voice (`mobile/lib/core/services/live_voice/`) implémente la capture audio PCM, le transport WebSocket sécurisé vers le backend FastAPI (`/api/v1/voice/live`) et la lecture audio PCM en streaming, sans modifier l'UI (`LiveVoiceScreen` / `ChatInputBar` réservés à une mission ultérieure).

### Composants

- `live_voice_models.dart` : Modèles typés (`LiveVoiceState`, `LiveVoiceClientEventType`, `LiveVoiceServerEventType`, `LiveVoiceQuota`, `LiveVoiceTranscript`, `LiveVoiceServerEvent`) et décodage base64 sécurisé.
- `live_audio_service.dart` : Capture microphone brute en mémoire (`LiveAudioService` + `LiveAudioRecorderAdapter` / `RecordAudioRecorderAdapter`).
- `live_audio_playback_service.dart` : Lecture PCM streaming progressive avec file bornée et purge instantanée (`LiveAudioPlaybackService` + `LivePcmPlayerAdapter` / `FlutterPcmSoundAdapter`).
- `live_voice_websocket_service.dart` : Client WebSocket (`LiveVoiceWebSocketService`) avec connecteurs conditionnels IO / Web (`ws_connector_io.dart`, `ws_connector_web.dart`, `ws_connector_stub.dart`), heartbeat `ping` (20 s), et reconnexion contrôlée (max 2 tentatives sur erreurs transitoires uniquement).
- `live_voice_service.dart` : Orchestrateur principal (`LiveVoiceService extends ChangeNotifier with WidgetsBindingObserver`) gérant le cycle de vie complet, la déconnexion sur logout `AuthService`, l'interruption (barge-in), le mute/unmute, les transcriptions et le cycle de vie Android.

## Plugins retenus

| Rôle | Package | Justification |
|---|---|---|
| Capture PCM brute | `record: ^6.0.0` (`6.2.1`) | Stream PCM 16-bit mono 16 kHz en mémoire avec echoCancel, noiseSuppress et autoGain natifs Android/iOS sans écriture disque. |
| Lecture PCM streaming | `flutter_pcm_sound: ^3.3.3` | Alimentation directe de buffers `Int16` 24 kHz mono sans fichiers temporaires, arrêt et libération rapides sur interruption. |
| Transport WebSocket | `web_socket_channel: ^3.0.3` | Support `IOWebSocketChannel` avec en-têtes `Authorization: Bearer <JWT>` sur mobile et `WebSocketChannel` sur Web. |

## Formats audio

- **Entrée microphone** : PCM 16-bit signed, mono (1 canal), `16000 Hz`, little-endian (`audio/pcm;rate=16000`), chunks alignés pairs <= `65536` octets. Aucun fichier audio n'est écrit sur le disque.
- **Sortie assistant** : PCM 16-bit signed, mono (1 canal), `24000 Hz`, little-endian (`audio/pcm;rate=24000`), décodé en mémoire via `ByteData` et borné à `48` chunks en file (drop-oldest en cas de backpressure).

## Protocole WebSocket client / serveur

- **Endpoint** : déduit dynamiquement de `AppConfig.apiBaseUrl` (`https://.../api` -> `wss://.../api/v1/voice/live`).
- **Authentification** : `Authorization: Bearer <accessToken>` depuis `AuthService`.
- **Événements client** : `start`, `config`, `audio_chunk`, `mute`, `unmute`, `interrupt`, `ping`, `end_session`.
- **Événements serveur gérés** : `session_ready`, `quota`, `status`, `listening`, `thinking`, `speaking`, `audio_chunk`, `audio`, `transcript_partial`, `transcript_final`, `transcript`, `assistant_transcript`, `interrupted`, `pong`, `error`, `session_end`.

## Permissions & Cycle de vie Android

- `AndroidManifest.xml` déclare déjà `RECORD_AUDIO`, `INTERNET`, `ACCESS_NETWORK_STATE`, `BLUETOOTH`, `BLUETOOTH_CONNECT`.
- Sur `AppLifecycleState.paused` ou `hidden`, `LiveVoiceService` coupe immédiatement la capture microphone, vide le buffer de lecture et envoie `mute` pour respecter les restrictions microphone en arrière-plan d'Android 14.
- Sur `AppLifecycleState.detached` ou déconnexion utilisateur (`AuthService`), la session est proprement terminée (`end_session`).

## Limites connues

- Aucun appel réseau réel vers le backend Render ou l'API Gemini Live n'a été exécuté en Mission 2.3 (validation par tests unitaires mockés + build APK).
- Sur Flutter Web, `WebSocketChannel.connect` ne permet pas d'injecter l'en-tête `Authorization` personnalisé ; le transport mobile IO utilise `IOWebSocketChannel.connect(..., headers: ...)`.
- L'interface utilisateur (`LiveVoiceScreen`, bouton dans `ChatInputBar` / Floating Glass Dock) sera intégrée lors de la prochaine mission.

## Interface Utilisateur Live Voice (Mission 2.4)

### Composants UI (`mobile/lib/features/live_voice/`)

- `screens/live_voice_screen.dart` : Écran immersif `LiveVoiceScreen` intégrant `SafeArea`, `PopScope`, barre supérieure avec badge `SD Live Voice` et bouton `Fermer`, pastilles d'état connexion/micro/audio/quota, `LiveVoiceOrb`, statut textuel en français, `LiveVoiceTranscriptPanel` et `LiveVoiceControls`.
- `widgets/live_voice_orb.dart` : Noyau IA `LiveVoiceOrb` léger basé sur un unique `AnimationController` + `CustomPainter` isolé par `RepaintBoundary` (sans shaders ni 3D lourds), compatible 60 Hz (TECNO POP 9) et `context.sdReduceMotion`.
- `widgets/live_voice_transcript_panel.dart` : Flux temps réel des transcriptions utilisateur et assistant, distinguant visuellement les transcriptions partielles (`en cours…`, style italique et bordure accentuée) avec auto-scroll intelligent.
- `widgets/live_voice_controls.dart` : Commandes ergonomiques reliées au moteur réel (`toggleMute()`, `interrupt()`, `endSession()`) avec prévention des doubles clics et cibles tactiles >= 56 px.

### Intégration Floating Glass Dock

- `mobile/lib/features/chat/widgets/chat_input_bar.dart` : Ajout d'un bouton discret `Mode Live Voice` (`Icons.graphic_eq_rounded`) dans la capsule Glass Dock entre la dictée vocale et l'envoi, sans modifier la disposition du chat ni perdre le texte en cours de saisie lors du retour.

### Navigation & Cycle de vie

- La fermeture de `LiveVoiceScreen` (bouton `Fermer`, bouton `Terminer` ou retour système Android via `PopScope`) appelle `endSession()`, coupe le microphone, vide le playback et libère le `LiveVoiceService` s'il est détenu par l'écran.

### Vérifications & Limites (Mission 2.4)

- Validation par tests widget mockés (`mobile/test/live_voice_ui_test.dart`) + tests de non-régression (`floating_glass_dock_test.dart`, `chat_lot2_redesign_test.dart`, `drawer_settings_profile_regression_test.dart`, `settings_test.dart`, `widget_test.dart`).
- Aucun test réseau réel Gemini Live ni validation physique sur TECNO POP 9 n'a été exécuté en Mission 2.4 ; cette validation physique fera l'objet de la mission suivante.
