import 'dart:async';
import 'dart:collection';
import 'dart:typed_data';

import 'package:flutter/widgets.dart';

import '../auth_service.dart';
import 'live_audio_playback_service.dart';
import 'live_audio_service.dart';
import 'live_voice_models.dart';
import 'live_voice_websocket_service.dart';

/// High-level orchestrator for a bidirectional Live Voice session.
///
/// Coordinates microphone capture ([LiveAudioService]), WebSocket transport
/// ([LiveVoiceWebSocketService]), progressive PCM playback
/// ([LiveAudioPlaybackService]), authentication state, and Android lifecycle.
class LiveVoiceService extends ChangeNotifier with WidgetsBindingObserver {
  LiveVoiceService({
    LiveAudioService? audioService,
    LiveAudioPlaybackService? playbackService,
    LiveVoiceWebSocketService? webSocketService,
    AuthService? authService,
    this.isAuthenticatedProvider,
    this.authListenable,
    bool observeAppLifecycle = true,
    this.maxTranscripts = 100,
  })  : _audioService = audioService ?? LiveAudioService(),
        _playbackService = playbackService ?? LiveAudioPlaybackService(),
        _authService = authService ?? AuthService() {
    _webSocketService = webSocketService ??
        LiveVoiceWebSocketService(
          authService: _authService,
          isAuthenticatedProvider: isAuthenticatedProvider,
        );
    (authListenable ?? _authService).addListener(_onAuthChanged);
    if (observeAppLifecycle) {
      try {
        WidgetsBinding.instance.addObserver(this);
        _observerAttached = true;
      } catch (_) {
        // WidgetsBinding may not be initialized in pure unit tests.
      }
    }
  }

  final LiveAudioService _audioService;
  final LiveAudioPlaybackService _playbackService;
  late final LiveVoiceWebSocketService _webSocketService;
  final AuthService _authService;
  final bool Function()? isAuthenticatedProvider;
  final Listenable? authListenable;
  final int maxTranscripts;

  bool get _isAuthenticated =>
      isAuthenticatedProvider?.call() ?? _authService.isAuthenticated;

  final List<LiveVoiceTranscript> _transcripts = <LiveVoiceTranscript>[];

  StreamSubscription<Uint8List>? _micSubscription;
  StreamSubscription<LiveVoiceServerEvent>? _wsEventSubscription;
  StreamSubscription<LiveVoiceConnectionStatus>? _wsStatusSubscription;

  LiveVoiceState _state = LiveVoiceState.idle;
  String? _sessionId;
  LiveVoiceQuota? _quota;
  String? _errorMessage;
  String _partialUserTranscript = '';
  String _partialAssistantTranscript = '';
  bool _muted = false;
  bool _observerAttached = false;
  bool _disposed = false;

  LiveVoiceState get state => _state;
  bool get isActive =>
      _state != LiveVoiceState.idle &&
      _state != LiveVoiceState.error &&
      _state != LiveVoiceState.ended;
  bool get isMuted => _muted;
  String? get sessionId => _sessionId;
  LiveVoiceQuota? get quota => _quota;
  String? get errorMessage => _errorMessage;
  List<LiveVoiceTranscript> get transcripts =>
      UnmodifiableListView<LiveVoiceTranscript>(_transcripts);
  String get partialUserTranscript => _partialUserTranscript;
  String get partialAssistantTranscript => _partialAssistantTranscript;
  LiveAudioService get audioService => _audioService;
  LiveAudioPlaybackService get playbackService => _playbackService;
  LiveVoiceWebSocketService get webSocketService => _webSocketService;

  Future<bool> startSession({
    String? language,
    String? conversationId,
    String? systemInstruction,
  }) async {
    if (_disposed) return false;
    if (isActive) return true;

    if (!_isAuthenticated) {
      _errorMessage = 'Please sign in before starting Live Voice.';
      _setState(LiveVoiceState.error);
      return false;
    }

    _errorMessage = null;
    _sessionId = null;
    _quota = null;
    _muted = false;
    _partialUserTranscript = '';
    _partialAssistantTranscript = '';
    _setState(LiveVoiceState.connecting);

    final micStarted = await _audioService.startCapture();
    if (!micStarted) {
      _errorMessage =
          _audioService.lastError ?? 'Microphone could not be started.';
      _setState(LiveVoiceState.error);
      return false;
    }

    await _playbackService.initialize();

    _bindSubscriptions();

    final connected = await _webSocketService.connect(
      language: language,
      conversationId: conversationId,
      systemInstruction: systemInstruction,
    );

    if (!connected) {
      await _unbindSubscriptions();
      await _audioService.stopCapture();
      await _playbackService.stopAndClear();
      _errorMessage =
          _webSocketService.lastError ?? 'Unable to connect to Live Voice.';
      _setState(LiveVoiceState.error);
      return false;
    }

    return true;
  }

  Future<void> setMuted(bool muted) async {
    if (!isActive && _state != LiveVoiceState.connecting) return;
    _muted = muted;
    _audioService.setMuted(muted);
    _webSocketService.sendMute(muted);
    notifyListeners();
  }

  Future<void> toggleMute() => setMuted(!_muted);

  /// Stops AI audio output immediately and notifies the backend of barge-in.
  Future<void> interrupt() async {
    if (!isActive) return;
    await _playbackService.stopAndClear();
    _webSocketService.sendInterrupt();
    _partialAssistantTranscript = '';
    if (_state == LiveVoiceState.speaking || _state == LiveVoiceState.thinking) {
      _setState(LiveVoiceState.listening);
    } else {
      notifyListeners();
    }
  }

  Future<void> endSession({String? reason}) async {
    if (_state == LiveVoiceState.idle || _state == LiveVoiceState.ended) {
      return;
    }

    _muted = false;
    if (reason == 'auth_logout') {
      _errorMessage = 'Session ended after sign out.';
    }
    _setState(LiveVoiceState.ended);

    await Future.wait<void>(<Future<void>>[
      _unbindSubscriptions(),
      _audioService.stopCapture(),
      _playbackService.stopAndClear(),
      _webSocketService.disconnect(sendEndSession: true),
    ]);
  }

  void clearTranscripts() {
    _transcripts.clear();
    _partialUserTranscript = '';
    _partialAssistantTranscript = '';
    notifyListeners();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (_disposed || !isActive) return;
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.hidden) {
      // Android 14 microphone privacy: mute/release mic and halt playback in background.
      unawaited(_handleBackgroundPause());
    } else if (state == AppLifecycleState.detached) {
      unawaited(endSession(reason: 'app_detached'));
    }
  }

  Future<void> _handleBackgroundPause() async {
    _muted = true;
    await _audioService.stopCapture();
    await _playbackService.stopAndClear();
    _webSocketService.sendMute(true);
    notifyListeners();
  }

  void _onAuthChanged() {
    if (!_isAuthenticated && isActive) {
      unawaited(endSession(reason: 'auth_logout'));
    }
  }

  void _bindSubscriptions() {
    _micSubscription?.cancel();
    _wsEventSubscription?.cancel();
    _wsStatusSubscription?.cancel();

    _micSubscription = _audioService.audioChunks.listen((chunk) {
      if (!_muted && _webSocketService.isConnected) {
        _webSocketService.sendAudioChunk(chunk);
      }
    });

    _wsEventSubscription = _webSocketService.events.listen(_handleServerEvent);
    _wsStatusSubscription =
        _webSocketService.connectionStatus.listen(_handleConnectionStatus);
  }

  Future<void> _unbindSubscriptions() async {
    await _micSubscription?.cancel();
    _micSubscription = null;
    await _wsEventSubscription?.cancel();
    _wsEventSubscription = null;
    await _wsStatusSubscription?.cancel();
    _wsStatusSubscription = null;
  }

  void _handleConnectionStatus(LiveVoiceConnectionStatus status) {
    if (_disposed) return;
    switch (status) {
      case LiveVoiceConnectionStatus.connecting:
        _setState(LiveVoiceState.connecting);
      case LiveVoiceConnectionStatus.reconnecting:
        _setState(LiveVoiceState.reconnecting);
      case LiveVoiceConnectionStatus.error:
        _errorMessage = _webSocketService.lastError ?? 'Live Voice error.';
        unawaited(_cleanupOnTerminalStop());
        _setState(LiveVoiceState.error);
      case LiveVoiceConnectionStatus.closed:
        if (isActive) {
          unawaited(_cleanupOnTerminalStop());
          _setState(LiveVoiceState.ended);
        }
      case LiveVoiceConnectionStatus.connected:
      case LiveVoiceConnectionStatus.disconnected:
        break;
    }
  }

  Future<void> _cleanupOnTerminalStop() async {
    await _unbindSubscriptions();
    await _audioService.stopCapture();
    await _playbackService.stopAndClear();
  }

  void _handleServerEvent(LiveVoiceServerEvent event) {
    if (_disposed) return;

    switch (event.type) {
      case LiveVoiceServerEventType.sessionReady:
        _sessionId = event.sessionId ?? (event.payload['session_id'] as String?);
        final quotaJson = event.payload['quota'];
        if (quotaJson is Map<String, dynamic>) {
          _quota = LiveVoiceQuota.fromJson(quotaJson);
        }
        _setState(LiveVoiceState.ready);

      case LiveVoiceServerEventType.quota:
        _quota = LiveVoiceQuota.fromJson(event.payload);
        notifyListeners();

      case LiveVoiceServerEventType.listening:
        _setState(LiveVoiceState.listening);

      case LiveVoiceServerEventType.thinking:
        _setState(LiveVoiceState.thinking);

      case LiveVoiceServerEventType.speaking:
        _setState(LiveVoiceState.speaking);

      case LiveVoiceServerEventType.status:
        final rawState = event.payload['state'] as String?;
        if (rawState == 'listening') {
          _setState(LiveVoiceState.listening);
        } else if (rawState == 'thinking') {
          _setState(LiveVoiceState.thinking);
        } else if (rawState == 'speaking') {
          _setState(LiveVoiceState.speaking);
        } else if (rawState == 'ready') {
          _setState(LiveVoiceState.ready);
        }

      case LiveVoiceServerEventType.audioChunk:
      case LiveVoiceServerEventType.audio:
        final bytes = event.decodeAudioBytes();
        if (bytes != null && bytes.isNotEmpty) {
          if (_state != LiveVoiceState.speaking) {
            _setState(LiveVoiceState.speaking);
          }
          unawaited(_playbackService.enqueueChunk(bytes));
        }

      case LiveVoiceServerEventType.interrupted:
        _partialAssistantTranscript = '';
        unawaited(_playbackService.stopAndClear());
        _setState(LiveVoiceState.listening);

      case LiveVoiceServerEventType.transcriptPartial:
        final text = (event.payload['text'] as String?) ?? '';
        final role = (event.payload['role'] as String?) ?? 'user';
        if (role == 'assistant') {
          _partialAssistantTranscript = text;
        } else {
          _partialUserTranscript = text;
        }
        notifyListeners();

      case LiveVoiceServerEventType.transcriptFinal:
      case LiveVoiceServerEventType.transcript:
        final text = ((event.payload['text'] as String?) ?? '').trim();
        final role = (event.payload['role'] as String?) ?? 'user';
        final isFinal = (event.payload['is_final'] as bool?) ??
            event.type == LiveVoiceServerEventType.transcriptFinal;
        if (isFinal) {
          if (role == 'assistant') {
            _partialAssistantTranscript = '';
          } else {
            _partialUserTranscript = '';
          }
          if (text.isNotEmpty) {
            _appendTranscript(role: role, text: text, isFinal: true);
          }
        } else if (role == 'assistant') {
          _partialAssistantTranscript = text;
        } else {
          _partialUserTranscript = text;
        }
        notifyListeners();

      case LiveVoiceServerEventType.assistantTranscript:
        final text = ((event.payload['text'] as String?) ?? '').trim();
        final isFinal = (event.payload['is_final'] as bool?) ?? true;
        if (isFinal) {
          _partialAssistantTranscript = '';
          if (text.isNotEmpty) {
            _appendTranscript(role: 'assistant', text: text, isFinal: true);
          }
        } else {
          _partialAssistantTranscript = text;
        }
        notifyListeners();

      case LiveVoiceServerEventType.error:
        _errorMessage =
            (event.payload['message'] as String?) ?? 'Live Voice error.';
        final fatal = event.payload['fatal'] == true;
        if (fatal) {
          unawaited(_cleanupOnTerminalStop());
          _setState(LiveVoiceState.error);
        } else {
          notifyListeners();
        }

      case LiveVoiceServerEventType.sessionEnd:
        unawaited(_cleanupOnTerminalStop());
        if (_state != LiveVoiceState.error) {
          _setState(LiveVoiceState.ended);
        }

      case LiveVoiceServerEventType.pong:
      case LiveVoiceServerEventType.unknown:
        break;
    }
  }

  void _appendTranscript({
    required String role,
    required String text,
    required bool isFinal,
  }) {
    if (_transcripts.length >= maxTranscripts) {
      _transcripts.removeAt(0);
    }
    _transcripts.add(
      LiveVoiceTranscript(
        role: role,
        text: text,
        isFinal: isFinal,
        timestamp: DateTime.now(),
      ),
    );
  }

  void _setState(LiveVoiceState next) {
    if (_disposed || _state == next) return;
    _state = next;
    notifyListeners();
  }

  @override
  void notifyListeners() {
    if (_disposed) return;
    super.notifyListeners();
  }

  @override
  void dispose() {
    if (_disposed) return;
    _disposed = true;
    (authListenable ?? _authService).removeListener(_onAuthChanged);
    if (_observerAttached) {
      try {
        WidgetsBinding.instance.removeObserver(this);
      } catch (_) {
        // Ignore if binding is no longer active.
      }
      _observerAttached = false;
    }
    unawaited(_unbindSubscriptions());
    unawaited(_audioService.dispose());
    unawaited(_playbackService.dispose());
    unawaited(_webSocketService.dispose());
    super.dispose();
  }
}
