import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_palette_extension.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_theme.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_tokens.dart';
import 'package:sd_chat_ai/shared/widgets/sd_button.dart';
import 'package:sd_chat_ai/shared/widgets/sd_card.dart';
import 'package:sd_chat_ai/shared/widgets/sd_responsive_shell.dart';
import 'package:sd_chat_ai/shared/widgets/sd_sheet_header.dart';
import 'package:sd_chat_ai/shared/widgets/sd_text_field.dart';

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  group('Design System Lot 1 — Thèmes & Tokens', () {
    testWidgets('propage SDChatPaletteExtension en mode sombre et clair avec accent dynamique', (tester) async {
      late SDChatPaletteExtension darkCaptured;
      late SDChatPaletteExtension lightCaptured;
      const customAccent = Color(0xFF10B981);

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.buildTheme(brightness: Brightness.light, accentColor: customAccent),
          darkTheme: SDChatTheme.buildTheme(brightness: Brightness.dark),
          themeMode: ThemeMode.dark,
          home: Builder(
            builder: (context) {
              darkCaptured = context.sdColors;
              return const SizedBox.shrink();
            },
          ),
        ),
      );

      expect(darkCaptured.background, const Color(0xFF08090A));
      expect(darkCaptured.surface, const Color(0xFF14171B));
      expect(darkCaptured.surfaceSecondary, const Color(0xFF1C2026));
      expect(darkCaptured.border, const Color(0xFF1F242B));
      expect(darkCaptured.accent, const Color(0xFFE5A93C));

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.buildTheme(brightness: Brightness.light, accentColor: customAccent),
          darkTheme: SDChatTheme.buildTheme(brightness: Brightness.dark),
          themeMode: ThemeMode.light,
          home: Builder(
            builder: (context) {
              lightCaptured = context.sdColors;
              return const SizedBox.shrink();
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(lightCaptured.background, const Color(0xFFF8FAFC));
      expect(lightCaptured.surface, const Color(0xFFFFFFFF));
      expect(lightCaptured.surfaceSecondary, const Color(0xFFF1F5F9));
      expect(lightCaptured.textPrimary, const Color(0xFF0F172A));
      expect(lightCaptured.accent, customAccent);

      final lerped = darkCaptured.lerp(lightCaptured, 0.5);
      expect(lerped, isA<SDChatPaletteExtension>());
    });

    test('vérifie la cohérence des tokens SDSpacing, SDRadius et SDBreakpoints', () {
      expect(SDSpacing.xs, 4.0);
      expect(SDSpacing.lg, 16.0);
      expect(SDRadius.md, 12.0);
      expect(SDBreakpoints.tablet, 720.0);
      expect(SDBreakpoints.contentMaxWidth, 780.0);
      expect(SDBreakpoints.sidebarWidth, 288.0);
    });
  });

  group('Design System Lot 1 — Composants atomiques & Semantics', () {
    testWidgets('SDButton gère les états normal, loading, disabled et Semantics', (tester) async {
      var tapped = 0;
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: Scaffold(
            body: Column(
              children: [
                SDButton(
                  label: 'Envoyer',
                  semanticLabel: 'Envoyer le message',
                  icon: Icons.send,
                  onPressed: () => tapped++,
                ),
                const SDButton(
                  label: 'Chargement',
                  isLoading: true,
                  onPressed: null,
                ),
                const SDButton(
                  label: 'Désactivé',
                  variant: SDButtonVariant.secondary,
                  onPressed: null,
                ),
              ],
            ),
          ),
        ),
      );

      await tester.tap(find.text('Envoyer'));
      expect(tapped, 1);
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      expect(find.bySemanticsLabel('Envoyer le message'), findsOneWidget);
    });

    testWidgets('SDCard, SDTextField et SDSheetHeader respectent le thème et Semantics', (tester) async {
      var closed = false;
      final ctrl = TextEditingController();

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.lightTheme,
          home: Scaffold(
            body: Column(
              children: [
                SDSheetHeader(
                  title: 'Paramètres',
                  subtitle: 'Apparence',
                  icon: Icons.palette_outlined,
                  onClose: () => closed = true,
                ),
                SDCard(
                  variant: SDCardVariant.accent,
                  semanticLabel: 'Carte de test',
                  child: SDTextField(
                    controller: ctrl,
                    label: 'Email',
                    hintText: 'nom@sd.ai',
                    errorText: 'Champ requis',
                  ),
                ),
              ],
            ),
          ),
        ),
      );

      expect(find.text('Paramètres'), findsOneWidget);
      expect(find.text('Champ requis'), findsOneWidget);
      expect(find.bySemanticsLabel('Fermer'), findsOneWidget);
      await tester.tap(find.byTooltip('Fermer'));
      expect(closed, isTrue);
      ctrl.dispose();
    });
  });

  group('Design System Lot 1 — SDResponsiveShell Breakpoints', () {
    Widget buildShell() {
      return MaterialApp(
        theme: SDChatTheme.darkTheme,
        home: SDResponsiveShell(
          title: const Text('SD CHAT AI'),
          sidebar: const Text('Historique'),
          body: Builder(
            builder: (context) => Container(
              key: const Key('main-content'),
              width: double.infinity,
              color: context.sdColors.surface,
              child: const Text('Conversation'),
            ),
          ),
        ),
      );
    }

    testWidgets('375 px (Mobile) : utilise Drawer et masque la barre latérale persistante', (tester) async {
      tester.view.physicalSize = const Size(375, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildShell());
      expect(find.text('Historique'), findsNothing);
      expect(find.byTooltip('Open navigation menu'), findsOneWidget);
    });

    testWidgets('768 px (Tablette) : affiche la barre latérale rétractable et centre le contenu', (tester) async {
      tester.view.physicalSize = const Size(768, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildShell());
      expect(find.text('Historique'), findsOneWidget);
      expect(find.byTooltip('Réduire le panneau latéral'), findsOneWidget);

      await tester.tap(find.byTooltip('Réduire le panneau latéral'));
      await tester.pumpAndSettle();
      expect(find.byTooltip('Afficher le panneau latéral'), findsOneWidget);
    });

    testWidgets('1280 px (Web) : contraint la zone principale à 780 px maximum', (tester) async {
      tester.view.physicalSize = const Size(1280, 900);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(buildShell());
      final box = tester.renderObject<RenderBox>(find.byKey(const Key('main-content')));
      expect(box.size.width, lessThanOrEqualTo(SDBreakpoints.contentMaxWidth));
      expect(box.size.width, SDBreakpoints.contentMaxWidth);
    });
  });
}
