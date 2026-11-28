import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_audio_playback_service.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_audio_service.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_voice_models.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_voice_service.dart';
import 'package:sd_chat_ai/core/services/live_voice/live_voice_websocket_service.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_theme.dart';
import 'package:sd_chat_ai/features/chat/widgets/chat_input_bar.dart';
import 'package:sd_chat_ai/features/live_voice/screens/live_voice_screen.dart';
import 'package:sd_chat_ai/features/live_voice/widgets/live_voice_orb.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

class _UiFakeRecorder implements LiveAudioRecorderAdapter {
  bool stopped = false;
  bool disposed = false;
  final StreamController<Uint8List> controller =
      StreamController<Uint8List>.broadcast();

  @override
  Future<bool> hasPermission() async => true;

  @override
  Future<Stream<Uint8List>> startStream({
    required int sampleRate,
    required int numChannels,
  }) async =>
      controller.stream;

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

class _UiFakePlayer implements LivePcmPlayerAdapter {
  int releaseCount = 0;

  @override
  Future<void> setup({required int sampleRate, required int channelCount}) async {}

  @override
  Future<void> setFeedThreshold(int frames) async {}

  @override
  void setFeedCallback(void Function(int remainingFrames)? callback) {}

  @override
  Future<void> feed(List<int> samples) async {}

  @override
  Future<void> play() async {}

  @override
  Future<void> release() async {
    releaseCount++;
  }
}

class _UiFakeSink implements WebSocketSink {
  _UiFakeSink(this._outgoing, this._onClose);

  final StreamController<dynamic> _outgoing;
  final Future<void> Function(int? code, String? reason) _onClose;

  @override
  void add(dynamic data) {
    if (!_outgoing.isClosed) _outgoing.add(data);
  }

  @override
  void addError(Object error, [StackTrace? stackTrace]) {}

  @override
  Future<dynamic> addStream(Stream<dynamic> stream) => _outgoing.addStream(stream);

  @override
  Future<dynamic> get done => _outgoing.done;

  @override
  Future<void> close([int? closeCode, String? closeReason]) =>
      _onClose(closeCode, closeReason);
}

class _UiFakeChannel implements WebSocketChannel {
  final StreamController<dynamic> incoming =
      StreamController<dynamic>.broadcast();
  final StreamController<dynamic> outgoing =
      StreamController<dynamic>.broadcast();
  final List<Map<String, dynamic>> sentMessages = <Map<String, dynamic>>[];
  bool closed = false;

  _UiFakeChannel() {
    outgoing.stream.listen((raw) {
      if (raw is String) {
        final decoded = jsonDecode(raw);
        if (decoded is Map<String, dynamic>) {
          sentMessages.add(decoded);
        }
      }
    });
  }

  void push(Map<String, dynamic> event) {
    if (!incoming.isClosed) {
      incoming.add(jsonEncode(event));
    }
  }

  @override
  int? get closeCode => null;

  @override
  String? get closeReason => null;

  @override
  String? get protocol => null;

  @override
  Future<void> get ready => Future<void>.value();

  @override
  Stream<dynamic> get stream => incoming.stream;

  @override
  late final WebSocketSink sink = _UiFakeSink(
    outgoing,
    (_, _) async {
      closed = true;
      unawaited(outgoing.close());
      unawaited(incoming.close());
    },
  );

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _TestHarness {
  _TestHarness() {
    recorder = _UiFakeRecorder();
    player = _UiFakePlayer();
    authNotifier = ValueNotifier<bool>(true);
    audio = LiveAudioService(recorder: recorder);
    playback = LiveAudioPlaybackService(player: player);
    ws = LiveVoiceWebSocketService(
      isAuthenticatedProvider: () => authNotifier.value,
      accessTokenProvider: () => 'jwt-ui-test',
      channelFactory: (_, {headers}) {
        final ch = _UiFakeChannel();
        channel = ch;
        return ch;
      },
    );
    service = LiveVoiceService(
      audioService: audio,
      playbackService: playback,
      webSocketService: ws,
      isAuthenticatedProvider: () => authNotifier.value,
      authListenable: authNotifier,
      observeAppLifecycle: false,
    );
  }

  late final _UiFakeRecorder recorder;
  late final _UiFakePlayer player;
  late final ValueNotifier<bool> authNotifier;
  late final LiveAudioService audio;
  late final LiveAudioPlaybackService playback;
  late final LiveVoiceWebSocketService ws;
  late final LiveVoiceService service;
  _UiFakeChannel? channel;
  bool _disposed = false;

  void dispose() {
    if (_disposed) return;
    _disposed = true;
    service.dispose();
    authNotifier.dispose();
  }
}

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  group('LiveVoiceScreen UI & États', () {
    testWidgets('Rend LiveVoiceScreen, Orb IA et transitions d\'état réelles',
        (tester) async {
      tester.view.physicalSize = const Size(360, 800); // TECNO POP 9 logical dp
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      final harness = _TestHarness();
      addTearDown(harness.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.lightTheme,
          darkTheme: SDChatTheme.darkTheme,
          themeMode: ThemeMode.dark,
          home: LiveVoiceScreen(liveVoiceService: harness.service),
        ),
      );
      await tester.pump();

      expect(find.byType(LiveVoiceOrb), findsOneWidget);
      expect(find.text('SD Live Voice'), findsOneWidget);

      // Session ready + listening
      harness.channel!.push(<String, dynamic>{
        'type': 'session_ready',
        'session_id': 'ui-1',
        'payload': <String, dynamic>{},
      });
      await tester.pump();
      expect(find.text('Prêt — Je vous écoute…'), findsOneWidget);

      harness.channel!.push(<String, dynamic>{
        'type': 'listening',
        'payload': <String, dynamic>{},
      });
      await tester.pump();
      expect(find.text('Je vous écoute…'), findsOneWidget);

      // Thinking
      harness.channel!.push(<String, dynamic>{
        'type': 'thinking',
        'payload': <String, dynamic>{},
      });
      await tester.pump();
      expect(find.text('Je réfléchis…'), findsOneWidget);

      // Speaking
      harness.channel!.push(<String, dynamic>{
        'type': 'speaking',
        'payload': <String, dynamic>{},
      });
      await tester.pump();
      expect(find.text('Je parle…'), findsOneWidget);
      expect(find.text('Audio IA actif'), findsOneWidget);

      // Interrupt button invokes real service.interrupt()
      await tester.tap(find.byTooltip('Interrompre la réponse IA'));
      await tester.pump();
      expect(
        harness.channel!.sentMessages.any((m) => m['type'] == 'interrupt'),
        isTrue,
      );
      expect(find.text('Je vous écoute…'), findsOneWidget);

      // Mute & unmute
      await tester.tap(find.byTooltip('Couper le microphone'));
      await tester.pump();
      expect(find.text('Microphone désactivé.'), findsOneWidget);
      expect(find.text('Micro muet'), findsOneWidget);

      await tester.tap(find.byTooltip('Réactiver le microphone'));
      await tester.pump();
      expect(find.text('Je vous écoute…'), findsOneWidget);

      // Error state
      harness.channel!.push(<String, dynamic>{
        'type': 'error',
        'payload': <String, dynamic>{
          'message': 'Erreur réseau temporaire',
          'fatal': true,
        },
      });
      await tester.pump();
      expect(find.text('Connexion interrompue'), findsOneWidget);
      expect(find.text('Réessayer'), findsOneWidget);

      harness.dispose();
    });

    testWidgets('Affiche transcriptions partielles, utilisateur et assistant',
        (tester) async {
      final harness = _TestHarness();
      addTearDown(harness.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: LiveVoiceScreen(liveVoiceService: harness.service),
        ),
      );
      await tester.pump();

      harness.channel!.push(<String, dynamic>{
        'type': 'session_ready',
        'session_id': 'ui-tr',
        'payload': <String, dynamic>{},
      });
      await tester.pump();

      harness.channel!.push(<String, dynamic>{
        'type': 'transcript_partial',
        'payload': <String, dynamic>{'role': 'user', 'text': 'Salut S'},
      });
      await tester.pump();
      expect(find.text('Vous (en cours…)'), findsOneWidget);
      expect(find.text('Salut S'), findsOneWidget);

      harness.channel!.push(<String, dynamic>{
        'type': 'transcript_final',
        'payload': <String, dynamic>{'role': 'user', 'text': 'Salut SD CHAT AI'},
      });
      harness.channel!.push(<String, dynamic>{
        'type': 'assistant_transcript',
        'payload': <String, dynamic>{
          'text': 'Bonjour ! Comment puis-je vous aider ?',
          'is_final': true,
        },
      });
      await tester.pump();

      expect(find.text('Vous'), findsOneWidget);
      expect(find.text('Salut SD CHAT AI'), findsOneWidget);
      expect(find.text('SD CHAT AI'), findsOneWidget);
      expect(
        find.text('Bonjour ! Comment puis-je vous aider ?'),
        findsOneWidget,
      );

      harness.dispose();
    });

    testWidgets('Terminer ferme l\'écran, arrête micro/playback et nettoie',
        (tester) async {
      final harness = _TestHarness();
      addTearDown(harness.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: Builder(
            builder: (context) => Scaffold(
              body: Center(
                child: ElevatedButton(
                  onPressed: () {
                    Navigator.of(context).push<void>(
                      MaterialPageRoute<void>(
                        builder: (_) =>
                            LiveVoiceScreen(liveVoiceService: harness.service),
                      ),
                    );
                  },
                  child: const Text('Ouvrir Live'),
                ),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Ouvrir Live'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(find.byType(LiveVoiceScreen), findsOneWidget);

      harness.channel!.push(<String, dynamic>{
        'type': 'session_ready',
        'session_id': 'ui-end',
        'payload': <String, dynamic>{},
      });
      await tester.pump();

      await tester.tap(find.byTooltip('Terminer la session vocale'));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 80));
      }
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.pump();

      expect(find.byType(LiveVoiceScreen), findsNothing);
      expect(harness.service.state, LiveVoiceState.ended);
      expect(harness.recorder.stopped, isTrue);
      expect(harness.channel!.closed, isTrue);
    });

    testWidgets('Respecte reduceMotion et thème clair sans overflow sur 360px',
        (tester) async {
      tester.view.physicalSize = const Size(360, 800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      final harness = _TestHarness();
      addTearDown(harness.dispose);

      await tester.pumpWidget(
        MediaQuery(
          data: const MediaQueryData(disableAnimations: true),
          child: MaterialApp(
            theme: SDChatTheme.lightTheme,
            home: LiveVoiceScreen(liveVoiceService: harness.service),
          ),
        ),
      );
      await tester.pump();

      expect(tester.takeException(), isNull);
      expect(find.byType(LiveVoiceOrb), findsOneWidget);

      harness.dispose();
    });
  });

  group('Intégration Floating Glass Dock', () {
    testWidgets(
        'Affiche le bouton Live Voice dans ChatInputBar sans overflow et conserve le texte saisi',
        (tester) async {
      tester.view.physicalSize = const Size(360, 800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      var openedLive = false;

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: Scaffold(
            body: Align(
              alignment: Alignment.bottomCenter,
              child: ChatInputBar(
                onSend: (_, _) {},
                onOpenLiveVoice: () => openedLive = true,
              ),
            ),
          ),
        ),
      );

      expect(find.byTooltip('Mode Live Voice'), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'Brouillon conservé');
      await tester.pump();

      await tester.tap(find.byTooltip('Mode Live Voice'));
      await tester.pump();

      expect(openedLive, isTrue);
      expect(find.text('Brouillon conservé'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
