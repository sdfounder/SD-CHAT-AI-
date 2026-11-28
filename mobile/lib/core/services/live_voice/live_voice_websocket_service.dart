import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:web_socket_channel/status.dart' as ws_status;
import 'package:web_socket_channel/web_socket_channel.dart';

import '../../config/app_config.dart';
import '../auth_service.dart';
import 'live_audio_service.dart';
import 'live_voice_models.dart';
import 'ws_connector_stub.dart'
    if (dart.library.io) 'ws_connector_io.dart'
    if (dart.library.html) 'ws_connector_web.dart';

/// Connection status of the Live Voice WebSocket transport.
enum LiveVoiceConnectionStatus {
  disconnected,
  connecting,
  connected,
  reconnecting,
  closed,
  error,
}

/// Factory signature for creating a [WebSocketChannel] (injectable for tests).
typedef LiveVoiceChannelFactory = WebSocketChannel Function(
  Uri uri, {
  Map<String, String>? headers,
});

/// Manages the WebSocket transport between Flutter and `/api/v1/voice/live`.
class LiveVoiceWebSocketService {
  LiveVoiceWebSocketService({
    AuthService? authService,
    this.isAuthenticatedProvider,
    this.accessTokenProvider,
    String? apiBaseUrl,
    LiveVoiceChannelFactory? channelFactory,
    this.heartbeatInterval = const Duration(seconds: 20),
    this.maxReconnectAttempts = 2,
    Duration Function(int attempt)? reconnectDelayBuilder,
  })  : _authService = authService ?? AuthService(),
        _apiBaseUrl = apiBaseUrl ?? AppConfig.apiBaseUrl,
        _channelFactory = channelFactory ?? connectLiveVoiceWebSocket,
        _reconnectDelayBuilder = reconnectDelayBuilder ?? _defaultReconnectDelay;

  final AuthService _authService;
  final bool Function()? isAuthenticatedProvider;
  final String? Function()? accessTokenProvider;

  bool get _isAuthenticated =>
      isAuthenticatedProvider?.call() ?? _authService.isAuthenticated;

  String? get _accessToken =>
      accessTokenProvider != null
          ? accessTokenProvider!()
          : _authService.accessToken;
  final String _apiBaseUrl;
  final LiveVoiceChannelFactory _channelFactory;
  final Duration heartbeatInterval;
  final int maxReconnectAttempts;
  final Duration Function(int attempt) _reconnectDelayBuilder;

  final StreamController<LiveVoiceServerEvent> _eventController =
      StreamController<LiveVoiceServerEvent>.broadcast();
  final StreamController<LiveVoiceConnectionStatus> _statusController =
      StreamController<LiveVoiceConnectionStatus>.broadcast();

  WebSocketChannel? _channel;
  StreamSubscription<dynamic>? _streamSubscription;
  Timer? _heartbeatTimer;
  Timer? _reconnectTimer;

  LiveVoiceConnectionStatus _status = LiveVoiceConnectionStatus.disconnected;
  int _reconnectAttempts = 0;
  bool _manualClose = false;
  bool _terminalError = false;
  bool _disposed = false;
  String? _lastError;

  String? _lastLanguage;
  String? _lastConversationId;
  String? _lastSystemInstruction;

  Stream<LiveVoiceServerEvent> get events => _eventController.stream;
  Stream<LiveVoiceConnectionStatus> get connectionStatus =>
      _statusController.stream;
  LiveVoiceConnectionStatus get status => _status;
  bool get isConnected => _status == LiveVoiceConnectionStatus.connected;
  int get reconnectAttempts => _reconnectAttempts;
  String? get lastError => _lastError;

  static Duration _defaultReconnectDelay(int attempt) {
    return Duration(milliseconds: 500 * attempt);
  }

  /// Converts an HTTP(S) API base URL into the Live Voice WS(S) endpoint URI.
  static Uri buildWebSocketUri(String apiBaseUrl) {
    final parsed = Uri.parse(apiBaseUrl.trim());
    final wsScheme = parsed.scheme == 'http' ? 'ws' : 'wss';

    var basePath = parsed.path;
    if (basePath.endsWith('/')) {
      basePath = basePath.substring(0, basePath.length - 1);
    }

    final String targetPath;
    if (basePath.endsWith('/api/v1/voice/live')) {
      targetPath = basePath;
    } else if (basePath.endsWith('/api')) {
      targetPath = '$basePath/v1/voice/live';
    } else if (basePath.isEmpty) {
      targetPath = '/api/v1/voice/live';
    } else {
      targetPath = '$basePath/api/v1/voice/live';
    }

    return parsed.replace(
      scheme: wsScheme,
      path: targetPath,
      query: null,
      fragment: null,
    );
  }

  Future<bool> connect({
    String? language,
    String? conversationId,
    String? systemInstruction,
  }) async {
    if (_disposed) return false;
    if (_status == LiveVoiceConnectionStatus.connecting ||
        _status == LiveVoiceConnectionStatus.connected) {
      return true;
    }
    if (!_isAuthenticated) {
      _lastError = 'Authentication required for Live Voice.';
      _terminalError = true;
      _setStatus(LiveVoiceConnectionStatus.error);
      return false;
    }

    _lastLanguage = language;
    _lastConversationId = conversationId;
    _lastSystemInstruction = systemInstruction;
    _manualClose = false;
    _terminalError = false;
    _reconnectAttempts = 0;

    return _openConnection(isReconnect: false);
  }

  Future<bool> _openConnection({required bool isReconnect}) async {
    if (_disposed) return false;

    await _teardownChannel(sendEndSession: false);

    _setStatus(
      isReconnect
          ? LiveVoiceConnectionStatus.reconnecting
          : LiveVoiceConnectionStatus.connecting,
    );

    final uri = buildWebSocketUri(_apiBaseUrl);
    final token = _accessToken;
    final headers = <String, String>{};
    if (token != null && token.isNotEmpty) {
      headers['Authorization'] = 'Bearer $token';
    }

    try {
      final channel = _channelFactory(
        uri,
        headers: headers.isEmpty ? null : headers,
      );
      _channel = channel;

      await channel.ready.timeout(const Duration(seconds: 15));

      if (_disposed || _manualClose) {
        await channel.sink.close(ws_status.normalClosure);
        return false;
      }

      _streamSubscription = channel.stream.listen(
        _handleIncomingMessage,
        onError: _handleStreamError,
        onDone: _handleStreamDone,
        cancelOnError: false,
      );

      _setStatus(LiveVoiceConnectionStatus.connected);
      _startHeartbeat();

      _sendRawJson(<String, dynamic>{
        'type': LiveVoiceClientEventType.start.wireName,
        'payload': <String, dynamic>{
          'input_mime_type': LiveAudioService.mimeType,
          'output_mime_type': 'audio/pcm;rate=24000',
          if (_lastLanguage != null && _lastLanguage!.isNotEmpty)
            'language': _lastLanguage,
          if (_lastConversationId != null && _lastConversationId!.isNotEmpty)
            'conversation_id': _lastConversationId,
          if (_lastSystemInstruction != null &&
              _lastSystemInstruction!.isNotEmpty)
            'system_instruction': _lastSystemInstruction,
        },
      });

      return true;
    } catch (error) {
      _lastError = _sanitizeConnectionError(error);
      if (_isAuthOrFatalError(error)) {
        _terminalError = true;
      }
      _setStatus(LiveVoiceConnectionStatus.error);
      return false;
    }
  }

  bool sendAudioChunk(Uint8List pcmBytes) {
    if (!isConnected || pcmBytes.isEmpty) return false;
    return _sendRawJson(<String, dynamic>{
      'type': LiveVoiceClientEventType.audioChunk.wireName,
      'payload': <String, dynamic>{
        'data': base64Encode(pcmBytes),
        'mime_type': LiveAudioService.mimeType,
      },
    });
  }

  bool sendMute(bool muted) {
    if (!isConnected) return false;
    return _sendRawJson(<String, dynamic>{
      'type': muted
          ? LiveVoiceClientEventType.mute.wireName
          : LiveVoiceClientEventType.unmute.wireName,
      'payload': const <String, dynamic>{},
    });
  }

  bool sendInterrupt() {
    if (!isConnected) return false;
    return _sendRawJson(<String, dynamic>{
      'type': LiveVoiceClientEventType.interrupt.wireName,
      'payload': const <String, dynamic>{},
    });
  }

  bool sendConfig(Map<String, dynamic> config) {
    if (!isConnected) return false;
    return _sendRawJson(<String, dynamic>{
      'type': LiveVoiceClientEventType.config.wireName,
      'payload': config,
    });
  }

  bool sendPing() {
    if (!isConnected) return false;
    return _sendRawJson(<String, dynamic>{
      'type': LiveVoiceClientEventType.ping.wireName,
      'payload': <String, dynamic>{
        'ts': DateTime.now().toUtc().toIso8601String(),
      },
    });
  }

  Future<void> disconnect({bool sendEndSession = true}) async {
    _manualClose = true;
    _reconnectTimer?.cancel();
    _reconnectTimer = null;
    _heartbeatTimer?.cancel();
    _heartbeatTimer = null;

    await _teardownChannel(sendEndSession: sendEndSession);

    if (!_disposed) {
      _setStatus(LiveVoiceConnectionStatus.closed);
    }
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    _manualClose = true;
    _reconnectTimer?.cancel();
    _reconnectTimer = null;
    _heartbeatTimer?.cancel();
    _heartbeatTimer = null;
    await disconnect(sendEndSession: false);
    await _eventController.close();
    await _statusController.close();
  }

  bool _sendRawJson(Map<String, dynamic> message) {
    final channel = _channel;
    if (channel == null || !isConnected) return false;
    try {
      channel.sink.add(jsonEncode(message));
      return true;
    } catch (error) {
      _lastError = 'Failed to send WebSocket frame: $error';
      return false;
    }
  }

  void _handleIncomingMessage(dynamic raw) {
    final event = LiveVoiceServerEvent.tryParse(raw);
    if (event == null) {
      // Ignore malformed payloads without crashing the session.
      return;
    }

    if (event.type == LiveVoiceServerEventType.error) {
      final fatal = event.payload['fatal'] == true;
      final code = (event.payload['code'] as String?) ?? '';
      _lastError = (event.payload['message'] as String?) ?? 'Live Voice error';
      if (fatal || _isFatalErrorCode(code)) {
        _terminalError = true;
      }
    } else if (event.type == LiveVoiceServerEventType.sessionEnd) {
      _manualClose = true;
    }

    if (!_eventController.isClosed) {
      _eventController.add(event);
    }
  }

  void _handleStreamError(Object error) {
    _lastError = _sanitizeConnectionError(error);
    if (_isAuthOrFatalError(error)) {
      _terminalError = true;
      _setStatus(LiveVoiceConnectionStatus.error);
      return;
    }
    _scheduleReconnectIfEligible();
  }

  void _handleStreamDone() {
    _heartbeatTimer?.cancel();
    _heartbeatTimer = null;

    final closeCode = _channel?.closeCode;
    if (closeCode == 1008 || closeCode == 4401 || closeCode == 4403) {
      _terminalError = true;
      _lastError ??= 'Live Voice session rejected ($closeCode).';
      _setStatus(LiveVoiceConnectionStatus.error);
      return;
    }

    if (_manualClose || _terminalError || _disposed) {
      if (_status != LiveVoiceConnectionStatus.error) {
        _setStatus(LiveVoiceConnectionStatus.closed);
      }
      return;
    }

    _scheduleReconnectIfEligible();
  }

  void _scheduleReconnectIfEligible() {
    if (_disposed || _manualClose || _terminalError) return;
    if (!_isAuthenticated) {
      _terminalError = true;
      _lastError = 'Session expired. Please sign in again.';
      _setStatus(LiveVoiceConnectionStatus.error);
      return;
    }
    if (_reconnectAttempts >= maxReconnectAttempts) {
      _setStatus(LiveVoiceConnectionStatus.error);
      return;
    }

    _reconnectAttempts++;
    _setStatus(LiveVoiceConnectionStatus.reconnecting);
    final delay = _reconnectDelayBuilder(_reconnectAttempts);

    _reconnectTimer?.cancel();
    _reconnectTimer = Timer(delay, () async {
      if (_disposed || _manualClose || _terminalError) return;
      final ok = await _openConnection(isReconnect: true);
      if (!ok && !_manualClose && !_terminalError) {
        _scheduleReconnectIfEligible();
      }
    });
  }

  void _startHeartbeat() {
    _heartbeatTimer?.cancel();
    _heartbeatTimer = Timer.periodic(heartbeatInterval, (_) {
      if (isConnected) {
        sendPing();
      }
    });
  }

  Future<void> _teardownChannel({required bool sendEndSession}) async {
    _heartbeatTimer?.cancel();
    _heartbeatTimer = null;

    final sub = _streamSubscription;
    _streamSubscription = null;
    if (sub != null) {
      await sub.cancel();
    }

    final channel = _channel;
    _channel = null;
    if (channel != null) {
      if (sendEndSession) {
        try {
          channel.sink.add(jsonEncode(<String, dynamic>{
            'type': LiveVoiceClientEventType.endSession.wireName,
            'payload': const <String, dynamic>{},
          }));
        } catch (_) {
          // Ignore send failures while closing.
        }
      }
      try {
        await channel.sink.close(ws_status.normalClosure);
      } catch (_) {
        // Ignore close errors.
      }
    }
  }

  bool _isFatalErrorCode(String code) {
    return const <String>{
      'unauthorized',
      'forbidden',
      'quota_exceeded',
      'session_limit_reached',
      'provider_unavailable',
    }.contains(code);
  }

  bool _isAuthOrFatalError(Object error) {
    final text = error.toString().toLowerCase();
    return text.contains('401') ||
        text.contains('403') ||
        text.contains('unauthorized') ||
        text.contains('forbidden');
  }

  String _sanitizeConnectionError(Object error) {
    final text = error.toString();
    if (text.contains('401') || text.contains('403')) {
      return 'Authentication rejected for Live Voice.';
    }
    return 'Live Voice connection error.';
  }

  void _setStatus(LiveVoiceConnectionStatus next) {
    if (_status == next || _statusController.isClosed) return;
    _status = next;
    _statusController.add(next);
  }
}
