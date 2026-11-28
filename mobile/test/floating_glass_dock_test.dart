import 'dart:ui';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sd_chat_ai/core/services/sync_service.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_theme.dart';
import 'package:sd_chat_ai/features/chat/screens/chat_screen.dart';
import 'package:sd_chat_ai/features/chat/widgets/chat_input_bar.dart';
import 'package:sd_chat_ai/shared/widgets/sd_responsive_shell.dart';

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  group('SD Floating Glass Dock — Design, Thèmes & Fonctionnalités', () {
    testWidgets('Rend avec BackdropFilter, ClipRRect et RepaintBoundary en thèmes sombre et clair',
        (tester) async {
      for (final mode in [ThemeMode.dark, ThemeMode.light]) {
        await tester.pumpWidget(
          MaterialApp(
            theme: SDChatTheme.lightTheme,
            darkTheme: SDChatTheme.darkTheme,
            themeMode: mode,
            home: Scaffold(
              body: Align(
                alignment: Alignment.bottomCenter,
                child: ChatInputBar(onSend: (_, _) {}),
              ),
            ),
          ),
        );

        expect(find.byType(ChatInputBar), findsOneWidget);
        expect(find.byType(BackdropFilter), findsOneWidget);
        expect(find.byType(ClipRRect), findsOneWidget);
        expect(find.byType(RepaintBoundary), findsAtLeastNWidgets(1));
        expect(find.byTooltip('Joindre une image ou un fichier texte'), findsOneWidget);
        expect(find.byTooltip('Activer la dictée vocale'), findsOneWidget);
        expect(find.byTooltip('Envoyer'), findsOneWidget);
      }
    });

    testWidgets('Respecte sdReduceMotion en désactivant le blur (sigma 0)', (tester) async {
      await tester.pumpWidget(
        MediaQuery(
          data: const MediaQueryData(disableAnimations: true),
          child: MaterialApp(
            theme: SDChatTheme.darkTheme,
            home: Scaffold(
              body: ChatInputBar(onSend: (_, _) {}),
            ),
          ),
        ),
      );

      final backdrop = tester.widget<BackdropFilter>(find.byType(BackdropFilter));
      expect(backdrop.filter, equals(ImageFilter.blur(sigmaX: 0, sigmaY: 0)));
    });

    testWidgets('Préserve saisie, envoi, arrêt de génération et clavier ouvert sans overflow',
        (tester) async {
      tester.view.physicalSize = const Size(375, 812);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      String? sent;
      var stopped = false;
      final streamingNotifier = ValueNotifier<bool>(false);

      await tester.pumpWidget(
        MediaQuery(
          data: const MediaQueryData(
            viewInsets: EdgeInsets.only(bottom: 300),
            padding: EdgeInsets.only(bottom: 24),
          ),
          child: MaterialApp(
            theme: SDChatTheme.darkTheme,
            home: SDResponsiveShell(
              floatingBottomBar: true,
              body: const Center(child: Text('Messages')),
              bottomBar: ValueListenableBuilder<bool>(
                valueListenable: streamingNotifier,
                builder: (_, streaming, _) => ChatInputBar(
                  onSend: (txt, _) => sent = txt,
                  isStreaming: streaming,
                  onStop: () => stopped = true,
                ),
              ),
            ),
          ),
        ),
      );

      await tester.enterText(find.byType(TextField), 'Test Glass Dock');
      await tester.pump();
      await tester.tap(find.byTooltip('Envoyer'));
      await tester.pump();
      expect(sent, equals('Test Glass Dock'));

      streamingNotifier.value = true;
      await tester.pump();
      await tester.tap(find.byTooltip('Arrêter la génération'));
      await tester.pump();
      expect(stopped, isTrue);
    });
  });

  group('SD Floating Glass Dock — Responsive & Padding Scroll', () {
    testWidgets('Utilise Stack flottant sur 375/700 px et Column docked sur 768/1280 px',
        (tester) async {
      for (final width in [375.0, 700.0, 768.0, 1280.0]) {
        tester.view.physicalSize = Size(width, 900);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          MaterialApp(
            theme: SDChatTheme.darkTheme,
            home: SDResponsiveShell(
              floatingBottomBar: true,
              body: const SizedBox.expand(),
              bottomBar: ChatInputBar(onSend: (_, _) {}),
            ),
          ),
        );
        await tester.pump();

        if (width < 720.0) {
          expect(find.byType(Positioned), findsAtLeastNWidgets(2));
        } else {
          expect(find.byType(Positioned), findsNothing);
        }
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    testWidgets('ChatScreen monte le Floating Glass Dock sur mobile 375 px et 720 px sans erreur',
        (tester) async {
      for (final width in [375.0, 720.0]) {
        tester.view.physicalSize = Size(width, 1600);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          MediaQuery(
            data: const MediaQueryData(
              padding: EdgeInsets.only(bottom: 24),
              disableAnimations: true,
            ),
            child: MaterialApp(
              theme: SDChatTheme.darkTheme,
              home: const ChatScreen(),
            ),
          ),
        );
        await tester.pump();
        expect(find.byType(ChatInputBar), findsOneWidget);
        expect(find.byType(BackdropFilter), findsOneWidget);

        await tester.pump(const Duration(seconds: 4));
        SyncService.instance.stopAutoSync();
      }
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });
  });
}
