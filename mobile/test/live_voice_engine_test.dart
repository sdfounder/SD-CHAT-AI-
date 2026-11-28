import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_audio_playback_service.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_audio_service.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_voice_models.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_voice_service.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_voice_websocket_service.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

class FakeRecorderAdapter implements LiveAudioRecorderAdapter {
  bool permissionGranted = true;
  Object? startError;
  bool started = false;
  bool stopped = false;
  bool disposed = false;
  int? lastSampleRate;
  int? lastNumChannels;

  final StreamController<Uint8List> controller =
      StreamController<Uint8List>.broadcast();

  @override
  Future<bool> hasPermission() async => permissionGranted;

  @override
  Future<Stream<Uint8List>> startStream({
    required int sampleRate,
    required int numChannels,
  }) async {
    if (startError != null) {
      throw startError!;
    }
    lastSampleRate = sampleRate;
    lastNumChannels = numChannels;
    started = true;
    return controller.stream;
  }

  @override
  Future<void> stop() async {
    stopped = true;
  }

  @override
  Future<void> dispose() async {
    disposed = true;
    await controller.close();
  }
}

class FakePcmPlayerAdapter implements LivePcmPlayerAdapter {
  int setupCount = 0;
  int playCount = 0;
  int releaseCount = 0;
  int? sampleRate;
  int? channelCount;
  int? feedThreshold;
  final List<List<int>> fedSamples = <List<int>>[];
  void Function(int remainingFrames)? feedCallback;

  @override
  Future<void> setup({
    required int sampleRate,
    required int channelCount,
  }) async {
    setupCount++;
    this.sampleRate = sampleRate;
    this.channelCount = channelCount;
  }

  @override
  Future<void> setFeedThreshold(int frames) async {
    feedThreshold = frames;
  }

  @override
  void setFeedCallback(void Function(int remainingFrames)? callback) {
    feedCallback = callback;
  }

  @override
  Future<void> feed(List<int> samples) async {
    fedSamples.add(samples);
  }

  @override
  Future<void> play() async {
    playCount++;
  }

  @override
  Future<void> release() async {
    releaseCount++;
  }
}

class FakeWebSocketSink implements WebSocketSink {
  FakeWebSocketSink(this._controller, this._onClose);

  final StreamController<dynamic> _controller;
  final Future<void> Function(int? closeCode, String? closeReason) _onClose;

  @override
  void add(dynamic data) {
    if (!_controller.isClosed) {
      _controller.add(data);
    }
  }

  @override
  void addError(Object error, [StackTrace? stackTrace]) {
    if (!_controller.isClosed) {
      _controller.addError(error, stackTrace);
    }
  }

  @override
  Future<dynamic> addStream(Stream<dynamic> stream) =>
      _controller.addStream(stream);

  @override
  Future<dynamic> get done => _controller.done;

  @override
  Future<void> close([int? closeCode, String? closeReason]) =>
      _onClose(closeCode, closeReason);
}

class FakeWebSocketChannel implements WebSocketChannel {
  FakeWebSocketChannel({this.readyError});

  final Object? readyError;
  final StreamController<dynamic> incoming =
      StreamController<dynamic>.broadcast();
  final StreamController<dynamic> outgoing =
      StreamController<dynamic>.broadcast();
  final List<Map<String, dynamic>> sentMessages = <Map<String, dynamic>>[];

  int? _closeCode;
  String? _closeReason;
  bool sinkClosed = false;

  FakeWebSocketChannel.withRecorder() : readyError = null {
    outgoing.stream.listen((raw) {
      if (raw is String) {
        final decoded = jsonDecode(raw);
        if (decoded is Map<String, dynamic>) {
          sentMessages.add(decoded);
        }
      }
    });
  }

  void pushServerEvent(Map<String, dynamic> event) {
    if (!incoming.isClosed) {
      incoming.add(jsonEncode(event));
    }
  }

  Future<void> simulateRemoteClose({int code = 1006, String? reason}) async {
    _closeCode = code;
    _closeReason = reason;
    await incoming.close();
  }

  @override
  int? get closeCode => _closeCode;

  @override
  String? get closeReason => _closeReason;

  @override
  String? get protocol => null;

  @override
  Future<void> get ready =>
      readyError != null ? Future<void>.error(readyError!) : Future<void>.value();

  @override
  Stream<dynamic> get stream => incoming.stream;

  @override
  late final WebSocketSink sink = FakeWebSocketSink(
    outgoing,
    (int? closeCode, String? closeReason) async {
      sinkClosed = true;
      _closeCode = closeCode;
      _closeReason = closeReason;
      if (!outgoing.isClosed) {
        await outgoing.close();
      }
      if (!incoming.isClosed) {
        await incoming.close();
      }
    },
  );

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  group('LiveAudioService', () {
    test('captures 16kHz mono PCM16 chunks and stops cleanly', () async {
      final recorder = FakeRecorderAdapter();
      final service = LiveAudioService(recorder: recorder);
      final received = <Uint8List>[];
      final sub = service.audioChunks.listen(received.add);

      final started = await service.startCapture();
      expect(started, isTrue);
      expect(service.status, LiveAudioStatus.capturing);
      expect(recorder.lastSampleRate, 16000);
      expect(recorder.lastNumChannels, 1);

      recorder.controller.add(Uint8List.fromList(<int>[1, 2, 3, 4]));
      await Future<void>.delayed(Duration.zero);

      expect(received, hasLength(1));
      expect(LiveAudioService.isValidPcm16Frame(received.first), isTrue);

      await service.stopCapture();
      expect(service.status, LiveAudioStatus.idle);
      expect(recorder.stopped, isTrue);

      await sub.cancel();
      await service.dispose();
      expect(recorder.disposed, isTrue);
    });

    test('handles denied microphone permission cleanly', () async {
      final recorder = FakeRecorderAdapter()..permissionGranted = false;
      final service = LiveAudioService(recorder: recorder);

      final started = await service.startCapture();
      expect(started, isFalse);
      expect(service.status, LiveAudioStatus.permissionDenied);
      expect(service.lastError, isNotNull);

      await service.dispose();
    });

    test('handles unavailable microphone hardware cleanly', () async {
      final recorder = FakeRecorderAdapter()
        ..startError = Exception('Audio device unavailable');
      final service = LiveAudioService(recorder: recorder);

      final started = await service.startCapture();
      expect(started, isFalse);
      expect(service.status, LiveAudioStatus.unavailable);

      await service.dispose();
    });

    test('aligns odd-byte PCM buffers and splits oversized chunks', () async {
      final recorder = FakeRecorderAdapter();
      final service = LiveAudioService(recorder: recorder);
      final received = <Uint8List>[];
      final sub = service.audioChunks.listen(received.add);

      await service.startCapture();

      // Odd length (3 bytes) -> emits 2 bytes, carries 1 byte to next chunk.
      recorder.controller.add(Uint8List.fromList(<int>[10, 20, 30]));
      recorder.controller.add(Uint8List.fromList(<int>[40]));
      // Oversized chunk (> 65536 bytes) -> split into <= 65536 even slices.
      recorder.controller.add(Uint8List(70000));
      await Future<void>.delayed(Duration.zero);

      expect(received.length, 4);
      expect(received[0], equals(Uint8List.fromList(<int>[10, 20])));
      expect(received[1], equals(Uint8List.fromList(<int>[30, 40])));
      expect(received[2].length, 65536);
      expect(received[3].length, 70000 - 65536);
      for (final chunk in received) {
        expect(LiveAudioService.isValidPcm16Frame(chunk), isTrue);
      }

      await sub.cancel();
      await service.dispose();
    });

    test('mute suppresses audio chunks without stopping recorder', () async {
      final recorder = FakeRecorderAdapter();
      final service = LiveAudioService(recorder: recorder);
      final received = <Uint8List>[];
      final sub = service.audioChunks.listen(received.add);

      await service.startCapture();
      service.setMuted(true);
      expect(service.status, LiveAudioStatus.muted);

      recorder.controller.add(Uint8List.fromList(<int>[1, 2, 3, 4]));
      await Future<void>.delayed(Duration.zero);
      expect(received, isEmpty);

      service.setMuted(false);
      recorder.controller.add(Uint8List.fromList(<int>[5, 6, 7, 8]));
      await Future<void>.delayed(Duration.zero);
      expect(received, hasLength(1));

      await sub.cancel();
      await service.dispose();
    });
  });

  group('LiveAudioPlaybackService', () {
    test('decodes 24kHz little-endian PCM16 and feeds progressively', () async {
      final player = FakePcmPlayerAdapter();
      final playback = LiveAudioPlaybackService(player: player);

      // Samples: 0x0100 = 256, 0xFF80 = -128 (LE: [0x00, 0x01, 0x80, 0xFF])
      await playback.enqueueChunk(Uint8List.fromList(<int>[0x00, 0x01, 0x80, 0xFF]));

      expect(player.setupCount, 1);
      expect(player.sampleRate, 24000);
      expect(player.channelCount, 1);
      expect(player.playCount, 1);
      expect(player.fedSamples, hasLength(1));
      expect(player.fedSamples.first, equals(<int>[256, -128]));

      await playback.dispose();
    });

    test('stopAndClear immediately flushes buffers and releases player', () async {
      final player = FakePcmPlayerAdapter();
      final playback = LiveAudioPlaybackService(player: player);

      await playback.enqueueChunk(Uint8List.fromList(<int>[0x01, 0x00]));
      await playback.stopAndClear();

      expect(playback.status, LivePlaybackStatus.stopped);
      expect(playback.queuedChunkCount, 0);
      expect(player.releaseCount, 1);

      await playback.dispose();
    });
  });

  group('LiveVoiceWebSocketService', () {
    test('builds WSS URI from AppConfig API base URL', () {
      expect(
        LiveVoiceWebSocketService.buildWebSocketUri(
          'https://sd-chat-ai-backend.onrender.com/api',
        ).toString(),
        'wss://sd-chat-ai-backend.onrender.com/api/v1/voice/live',
      );
      expect(
        LiveVoiceWebSocketService.buildWebSocketUri(
          'http://localhost:8000/api',
        ).toString(),
        'ws://localhost:8000/api/v1/voice/live',
      );
    });

    test('connects with Bearer JWT, sends start, and closes cleanly', () async {
      Uri? connectedUri;
      Map<String, String>? connectedHeaders;
      late FakeWebSocketChannel channel;

      final ws = LiveVoiceWebSocketService(
        apiBaseUrl: 'https://sd-chat-ai-backend.onrender.com/api',
        isAuthenticatedProvider: () => true,
        accessTokenProvider: () => 'jwt-test-token',
        channelFactory: (uri, {headers}) {
          connectedUri = uri;
          connectedHeaders = headers;
          channel = FakeWebSocketChannel.withRecorder();
          return channel;
        },
      );

      final ok = await ws.connect(language: 'fr');
      expect(ok, isTrue);
      expect(
        connectedUri.toString(),
        'wss://sd-chat-ai-backend.onrender.com/api/v1/voice/live',
      );
      expect(connectedHeaders?['Authorization'], 'Bearer jwt-test-token');

      await Future<void>.delayed(Duration.zero);
      expect(channel.sentMessages.first['type'], 'start');
      expect(channel.sentMessages.first['payload']['language'], 'fr');

      await ws.disconnect(sendEndSession: true);
      expect(channel.sentMessages.last['type'], 'end_session');
      expect(channel.sinkClosed, isTrue);
      await ws.dispose();
    });

    test('rejects connection when user is not authenticated', () async {
      var factoryCalled = false;
      final ws = LiveVoiceWebSocketService(
        isAuthenticatedProvider: () => false,
        accessTokenProvider: () => null,
        channelFactory: (uri, {headers}) {
          factoryCalled = true;
          return FakeWebSocketChannel.withRecorder();
        },
      );

      final ok = await ws.connect();
      expect(ok, isFalse);
      expect(factoryCalled, isFalse);
      expect(ws.status, LiveVoiceConnectionStatus.error);
      await ws.dispose();
    });

    test('handles malformed JSON and unknown event types without crashing', () async {
      late FakeWebSocketChannel channel;
      final ws = LiveVoiceWebSocketService(
        isAuthenticatedProvider: () => true,
        accessTokenProvider: () => 'jwt-token',
        channelFactory: (uri, {headers}) {
          channel = FakeWebSocketChannel.withRecorder();
          return channel;
        },
      );

      final events = <LiveVoiceServerEvent>[];
      final sub = ws.events.listen(events.add);

      await ws.connect();
      channel.incoming.add('{not-valid-json');
      channel.incoming.add(jsonEncode(<String, dynamic>{'type': 'future_event'}));
      channel.pushServerEvent(<String, dynamic>{
        'type': 'listening',
        'payload': <String, dynamic>{},
      });

      await Future<void>.delayed(Duration.zero);
      expect(events, hasLength(2));
      expect(events[0].type, LiveVoiceServerEventType.unknown);
      expect(events[1].type, LiveVoiceServerEventType.listening);

      await sub.cancel();
      await ws.dispose();
    });

    test('reconnects on transient drop up to maxReconnectAttempts', () async {
      final channels = <FakeWebSocketChannel>[];
      final ws = LiveVoiceWebSocketService(
        isAuthenticatedProvider: () => true,
        accessTokenProvider: () => 'jwt-token',
        maxReconnectAttempts: 2,
        reconnectDelayBuilder: (_) => const Duration(milliseconds: 5),
        channelFactory: (uri, {headers}) {
          final ch = FakeWebSocketChannel.withRecorder();
          channels.add(ch);
          return ch;
        },
      );

      await ws.connect();
      expect(channels, hasLength(1));

      await channels.first.simulateRemoteClose(code: 1006);
      await Future<void>.delayed(const Duration(milliseconds: 30));

      expect(ws.reconnectAttempts, 1);
      expect(channels, hasLength(2));
      expect(ws.isConnected, isTrue);

      await ws.dispose();
    });

    test('does not reconnect on fatal policy/auth close (1008)', () async {
      final channels = <FakeWebSocketChannel>[];
      final ws = LiveVoiceWebSocketService(
        isAuthenticatedProvider: () => true,
        accessTokenProvider: () => 'jwt-token',
        maxReconnectAttempts: 2,
        reconnectDelayBuilder: (_) => const Duration(milliseconds: 5),
        channelFactory: (uri, {headers}) {
          final ch = FakeWebSocketChannel.withRecorder();
          channels.add(ch);
          return ch;
        },
      );

      await ws.connect();
      await channels.first.simulateRemoteClose(code: 1008);
      await Future<void>.delayed(const Duration(milliseconds: 30));

      expect(ws.reconnectAttempts, 0);
      expect(channels, hasLength(1));
      expect(ws.status, LiveVoiceConnectionStatus.error);

      await ws.dispose();
    });
  });

  group('LiveVoiceService orchestrator', () {
    late FakeRecorderAdapter recorder;
    late FakePcmPlayerAdapter player;
    late FakeWebSocketChannel channel;
    late ValueNotifier<bool> authNotifier;
    late LiveVoiceService liveVoice;

    setUp(() {
      recorder = FakeRecorderAdapter();
      player = FakePcmPlayerAdapter();
      authNotifier = ValueNotifier<bool>(true);

      final audio = LiveAudioService(recorder: recorder);
      final playback = LiveAudioPlaybackService(player: player);
      final ws = LiveVoiceWebSocketService(
        isAuthenticatedProvider: () => authNotifier.value,
        accessTokenProvider: () => authNotifier.value ? 'jwt-ok' : null,
        channelFactory: (uri, {headers}) {
          channel = FakeWebSocketChannel.withRecorder();
          return channel;
        },
      );

      liveVoice = LiveVoiceService(
        audioService: audio,
        playbackService: playback,
        webSocketService: ws,
        isAuthenticatedProvider: () => authNotifier.value,
        authListenable: authNotifier,
        observeAppLifecycle: false,
      );
    });

    tearDown(() {
      liveVoice.dispose();
      authNotifier.dispose();
    });

    test('handles session_ready, quota, audio_chunk, transcripts, mute, interrupt, session_end', () async {
      final started = await liveVoice.startSession(language: 'fr');
      expect(started, isTrue);
      expect(liveVoice.isActive, isTrue);

      channel.pushServerEvent(<String, dynamic>{
        'type': 'session_ready',
        'session_id': 'sess-123',
        'payload': <String, dynamic>{
          'quota': <String, dynamic>{
            'plan': 'pro',
            'daily_limit_seconds': 3600,
            'used_seconds': 60,
            'remaining_seconds': 3540,
            'max_session_seconds': 900,
          },
        },
      });
      await Future<void>.delayed(Duration.zero);

      expect(liveVoice.state, LiveVoiceState.ready);
      expect(liveVoice.sessionId, 'sess-123');
      expect(liveVoice.quota?.plan, 'pro');
      expect(liveVoice.quota?.remainingSeconds, 3540);

      // Stream mic audio -> sent as audio_chunk
      recorder.controller.add(Uint8List.fromList(<int>[1, 2, 3, 4]));
      await Future<void>.delayed(Duration.zero);
      expect(
        channel.sentMessages.any((m) => m['type'] == 'audio_chunk'),
        isTrue,
      );

      // Receive transcripts (partial then final)
      channel.pushServerEvent(<String, dynamic>{
        'type': 'transcript_partial',
        'payload': <String, dynamic>{'role': 'user', 'text': 'Bonj'},
      });
      await Future<void>.delayed(Duration.zero);
      expect(liveVoice.partialUserTranscript, 'Bonj');

      channel.pushServerEvent(<String, dynamic>{
        'type': 'transcript_final',
        'payload': <String, dynamic>{'role': 'user', 'text': 'Bonjour SD'},
      });
      await Future<void>.delayed(Duration.zero);
      expect(liveVoice.partialUserTranscript, isEmpty);
      expect(liveVoice.transcripts.last.text, 'Bonjour SD');

      // Receive AI audio_chunk -> transitions to speaking & feeds 24kHz player
      final pcmOut = Uint8List.fromList(<int>[0x10, 0x00, 0x20, 0x00]);
      channel.pushServerEvent(<String, dynamic>{
        'type': 'audio_chunk',
        'payload': <String, dynamic>{'data': base64Encode(pcmOut)},
      });
      await Future<void>.delayed(Duration.zero);
      expect(liveVoice.state, LiveVoiceState.speaking);
      expect(player.fedSamples, isNotEmpty);

      // Mute / unmute
      await liveVoice.toggleMute();
      expect(liveVoice.isMuted, isTrue);
      expect(channel.sentMessages.any((m) => m['type'] == 'mute'), isTrue);

      await liveVoice.toggleMute();
      expect(liveVoice.isMuted, isFalse);
      expect(channel.sentMessages.any((m) => m['type'] == 'unmute'), isTrue);

      // Interrupt (barge-in) clears playback immediately & sends interrupt
      await liveVoice.interrupt();
      await Future<void>.delayed(Duration.zero);
      expect(player.releaseCount, greaterThanOrEqualTo(1));
      expect(channel.sentMessages.any((m) => m['type'] == 'interrupt'), isTrue);
      expect(liveVoice.state, LiveVoiceState.listening);

      // Server ends session
      channel.pushServerEvent(<String, dynamic>{
        'type': 'session_end',
        'payload': <String, dynamic>{'reason': 'completed'},
      });
      await Future<void>.delayed(Duration.zero);
      expect(liveVoice.state, LiveVoiceState.ended);
      expect(liveVoice.isActive, isFalse);
    });

    test('terminates session immediately on user logout', () async {
      await liveVoice.startSession();
      channel.pushServerEvent(<String, dynamic>{
        'type': 'session_ready',
        'session_id': 'sess-logout',
        'payload': <String, dynamic>{},
      });
      await Future<void>.delayed(Duration.zero);
      expect(liveVoice.isActive, isTrue);

      authNotifier.value = false;
      await Future<void>.delayed(Duration.zero);

      expect(liveVoice.state, LiveVoiceState.ended);
      expect(recorder.stopped, isTrue);
      expect(channel.sinkClosed, isTrue);
    });

    test('pauses microphone and clears playback on Android background lifecycle', () async {
      await liveVoice.startSession();
      channel.pushServerEvent(<String, dynamic>{
        'type': 'session_ready',
        'session_id': 'sess-bg',
        'payload': <String, dynamic>{},
      });
      await Future<void>.delayed(Duration.zero);

      liveVoice.didChangeAppLifecycleState(AppLifecycleState.paused);
      await Future<void>.delayed(Duration.zero);

      expect(liveVoice.isMuted, isTrue);
      expect(recorder.stopped, isTrue);
      expect(channel.sentMessages.any((m) => m['type'] == 'mute'), isTrue);
    });
  });
}
