import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sd_chat_ai/shared/widgets/sd_loading_indicator.dart';

void main() {
  group('SD CHAT AI — SD LOADING SYSTEM Tests Unitaires', () {
    testWidgets('Mode LOADING_MAJOR rend l\'anneau bicolore rouge/blanc et le monogramme SD', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Center(
              child: SdLoadingIndicator.major(
                message: 'Connexion à l\'IA sécurisée...',
              ),
            ),
          ),
        ),
      );

      expect(find.bySubtype<SdLoadingIndicator>(), findsOneWidget);
      expect(find.text('Connexion à l\'IA sécurisée...'), findsOneWidget);
      expect(find.text('SD'), findsOneWidget);
      expect(find.byType(CustomPaint), findsAtLeastNWidgets(1));

      await tester.pump(const Duration(milliseconds: 300));
    });

    testWidgets('Mode LOADING_MINI compact et sans logo central', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Center(
              child: SdLoadingIndicator.mini(
                size: 20,
              ),
            ),
          ),
        ),
      );

      expect(find.bySubtype<SdLoadingIndicator>(), findsOneWidget);
      expect(find.text('SD'), findsNothing);
      await tester.pump(const Duration(milliseconds: 200));
    });

    testWidgets('Mode LOADING_SUCCESS et LOADING_ERROR', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                SdLoadingIndicator.success(message: 'Message envoyé'),
                SdLoadingIndicator.error(message: 'Erreur réseau'),
              ],
            ),
          ),
        ),
      );

      expect(find.bySubtype<SdLoadingIndicator>(), findsNWidgets(2));
      expect(find.text('Message envoyé'), findsOneWidget);
      expect(find.text('Erreur réseau'), findsOneWidget);
      expect(find.byIcon(Icons.check_rounded), findsOneWidget);
      expect(find.byIcon(Icons.close_rounded), findsOneWidget);
    });

    testWidgets('SdLoadingOverlay plein écran pour synchronisation', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: SizedBox.expand(
              child: SdLoadingOverlay(
                isLoading: true,
                message: 'Chargement de l\'espace...',
                child: Text('Chat Content'),
              ),
            ),
          ),
        ),
      );

      expect(find.text('Chat Content'), findsOneWidget);
      expect(find.text('Chargement de l\'espace...'), findsOneWidget);
      expect(find.bySubtype<SdLoadingIndicator>(), findsOneWidget);
    });
  });
}
