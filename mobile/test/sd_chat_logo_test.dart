import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sd_chat_ai/shared/widgets/sd_chat_logo_widget.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('SD CHAT AI - Official Branding & Logo Widget Tests', () {
    testWidgets('1. SDChatLogo renders properly with default and custom sizes', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                SDChatLogo(size: 32),
                SDChatLogo(size: 64, withGlow: true),
              ],
            ),
          ),
        ),
      );

      expect(find.byType(SDChatLogo), findsNWidgets(2));
      expect(find.byType(Image), findsNWidgets(2));
    });

    testWidgets('2. SDChatAnimatedLogo animates and renders', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: Scaffold(
            body: SDChatAnimatedLogo(size: 80, pulse: true),
          ),
        ),
      );

      expect(find.byType(SDChatAnimatedLogo), findsOneWidget);
      expect(find.byType(SDChatLogo), findsOneWidget);

      // Advance animation frames
      await tester.pump(const Duration(milliseconds: 300));
      await tester.pump(const Duration(milliseconds: 600));
    });

    testWidgets('3. SDChatSplashScreen displays official logo, title, and creator footer', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          home: SDChatSplashScreen(statusMessage: 'Initialisation des services...'),
        ),
      );

      expect(find.byType(SDChatSplashScreen), findsOneWidget);
      expect(find.byType(SDChatAnimatedLogo), findsOneWidget);
      expect(find.text('SD CHAT AI'), findsOneWidget);
      expect(find.text('L\'intelligence conversationnelle avancée'), findsOneWidget);
      expect(find.text('Initialisation des services...'), findsOneWidget);
      expect(find.text('SD — Build the Future with AI • Sekou Diaby'), findsOneWidget);

      await tester.pump(const Duration(milliseconds: 500));
    });
  });
}
