import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:sd_chat_ai/core/services/auth_service.dart';
import 'package:sd_chat_ai/core/services/onboarding_service.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_theme.dart';
import 'package:sd_chat_ai/features/auth/screens/login_screen.dart';
import 'package:sd_chat_ai/features/onboarding/screens/onboarding_screen.dart';
import 'package:sd_chat_ai/features/premium/screens/premium_screen.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    await OnboardingService.instance.resetForTesting();
    await OnboardingService.instance.initialize(force: true);
  });

  group('Lot 3 — Onboarding Premium & Persistance', () {
    testWidgets('Navigation onboarding 4 écrans, réduction animations et persistance', (tester) async {
      var completedCalled = false;

      await tester.pumpWidget(
        MediaQuery(
          data: const MediaQueryData(disableAnimations: true),
          child: MaterialApp(
            theme: SDChatTheme.lightTheme,
            darkTheme: SDChatTheme.darkTheme,
            themeMode: ThemeMode.dark,
            home: OnboardingScreen(
              onCompleted: () => completedCalled = true,
            ),
          ),
        ),
      );

      expect(find.text('Discutez avec SD CHAT AI'), findsOneWidget);
      expect(find.text('Passer'), findsOneWidget);
      expect(find.text('Suivant'), findsOneWidget);

      await tester.tap(find.text('Suivant'));
      await tester.pumpAndSettle();
      expect(find.text('Images et documents'), findsOneWidget);

      await tester.tap(find.text('Suivant'));
      await tester.pumpAndSettle();
      expect(find.text('Utilisez votre voix'), findsOneWidget);

      await tester.tap(find.text('Suivant'));
      await tester.pumpAndSettle();
      expect(find.text('Vos conversations restent avec vous'), findsOneWidget);
      expect(find.text('Commencer avec SD CHAT AI'), findsOneWidget);

      await tester.tap(find.text('Commencer avec SD CHAT AI'));
      await tester.pump();

      expect(completedCalled, isTrue);
      expect(OnboardingService.instance.isOnboardingCompleted, isTrue);
    });

    test('Persistance de l\'onboarding conservée après déconnexion', () async {
      await OnboardingService.instance.completeOnboarding();
      expect(OnboardingService.instance.isOnboardingCompleted, isTrue);

      await AuthService().signOut();
      expect(OnboardingService.instance.isOnboardingCompleted, isTrue);
    });
  });

  group('Lot 3 — LoginScreen Connexion, Inscription, Thèmes & Responsive', () {
    testWidgets('LoginScreen rend en sombre/clair sur 375, 768 et 1280 px et valide les champs', (tester) async {
      final semantics = tester.ensureSemantics();

      for (final width in [375.0, 768.0, 1280.0]) {
        tester.view.physicalSize = Size(width, 900);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          MaterialApp(
            theme: SDChatTheme.lightTheme,
            darkTheme: SDChatTheme.darkTheme,
            themeMode: width == 768.0 ? ThemeMode.light : ThemeMode.dark,
            home: const LoginScreen(),
          ),
        );
        await tester.pump();

        expect(find.text('SD CHAT AI'), findsOneWidget);
        expect(find.text('Se connecter'), findsOneWidget);
        expect(find.text('Continuer avec SD ID'), findsOneWidget);
        expect(find.text('Continuer avec Google'), findsOneWidget);
        expect(find.bySemanticsLabel('Continuer avec SD ID'), findsOneWidget);
      }

      // Basculer en mode inscription et tester la validation
      await tester.tap(find.text('Créer un compte'));
      await tester.pumpAndSettle();

      expect(find.text('Créer mon compte'), findsOneWidget);
      expect(find.bySemanticsLabel('Nom complet ou pseudonyme'), findsAtLeastNWidgets(1));
      expect(find.bySemanticsLabel('Confirmer le mot de passe'), findsAtLeastNWidgets(1));

      await tester.tap(find.text('Créer mon compte'));
      await tester.pump();

      expect(find.text('Veuillez saisir votre nom ou pseudo'), findsOneWidget);
      expect(find.text('Veuillez saisir votre adresse email'), findsOneWidget);
      expect(find.text('Veuillez saisir votre mot de passe'), findsOneWidget);
      expect(find.text('Veuillez confirmer votre mot de passe'), findsOneWidget);

      semantics.dispose();
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });
  });

  group('Lot 3 — PremiumScreen Tarifs GNF, Sélection, Thèmes & Responsive', () {
    testWidgets('PremiumScreen affiche les 4 offres GNF, gère la sélection et s\'adapte à 375/768/1280 px', (tester) async {
      final semantics = tester.ensureSemantics();

      for (final width in [375.0, 768.0, 1280.0]) {
        tester.view.physicalSize = Size(width, 900);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          MaterialApp(
            theme: SDChatTheme.lightTheme,
            darkTheme: SDChatTheme.darkTheme,
            themeMode: width == 768.0 ? ThemeMode.light : ThemeMode.dark,
            home: const PremiumScreen(),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('SD CHAT AI Premium'), findsOneWidget);
        expect(find.text('0 GNF'), findsAtLeastNWidgets(1));
        expect(find.text('10 000 GNF'), findsAtLeastNWidgets(1));
        expect(find.text('50 000 GNF'), findsOneWidget);
        expect(find.text('250 000 GNF'), findsOneWidget);
      }

      // Sélectionner VIP puis Black Ultra
      await tester.tap(find.text('VIP'));
      await tester.pumpAndSettle();
      expect(find.text('Passer à SD VIP (50 000 GNF)'), findsOneWidget);

      await tester.tap(find.text('BLACK PREMIUM ULTRA'));
      await tester.pumpAndSettle();
      expect(
        find.text('Passer à SD BLACK PREMIUM ULTRA (250 000 GNF)'),
        findsOneWidget,
      );

      // Retour sur FREE
      await tester.tap(find.text('FREE'));
      await tester.pumpAndSettle();
      expect(find.text('Vous utilisez actuellement SD FREE'), findsOneWidget);

      semantics.dispose();
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });
  });
}
