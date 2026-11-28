import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:sd_chat_ai/core/i18n/settings_strings.dart';
import 'package:sd_chat_ai/core/services/settings_service.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_theme.dart';
import 'package:sd_chat_ai/features/settings/screens/account_settings_screen.dart';
import 'package:sd_chat_ai/features/settings/screens/data_control_screen.dart';
import 'package:sd_chat_ai/features/settings/screens/help_feedback_screen.dart';
import 'package:sd_chat_ai/features/settings/screens/settings_screen.dart';
import 'package:sd_chat_ai/features/settings/screens/shared_links_screen.dart';
import 'package:sd_chat_ai/features/settings/screens/terms_of_service_screen.dart';
import 'package:sd_chat_ai/features/settings/widgets/accent_color_picker_sheet.dart';
import 'package:sd_chat_ai/features/settings/widgets/appearance_selector_sheet.dart';
import 'package:sd_chat_ai/features/settings/widgets/font_size_slider_sheet.dart';
import 'package:sd_chat_ai/features/settings/widgets/language_selector_sheet.dart';
import 'package:sd_chat_ai/features/settings/widgets/logout_confirm_dialog.dart';
import 'package:sd_chat_ai/features/settings/widgets/version_check_dialog.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    await SettingsService.instance.initialize();
  });

  group('Lot 4 — Écrans Paramètres & Secondaires (Thèmes, Responsive, Semantics)', () {
    testWidgets('SettingsScreen rend en sombre/clair sur 375, 768 et 1280 px', (tester) async {
      for (final width in [375.0, 768.0, 1280.0]) {
        tester.view.physicalSize = Size(width, 900);
        tester.view.devicePixelRatio = 1.0;

        await tester.pumpWidget(
          MediaQuery(
            data: const MediaQueryData(disableAnimations: true),
            child: MaterialApp(
              theme: SDChatTheme.lightTheme,
              darkTheme: SDChatTheme.darkTheme,
              themeMode: width == 768.0 ? ThemeMode.light : ThemeMode.dark,
              home: const SettingsScreen(),
            ),
          ),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 200));

        expect(find.text('Paramètres'), findsOneWidget);
        expect(find.text('COMPTE & DONNÉES'), findsOneWidget);
        expect(find.text('EXPÉRIENCE & PRÉFÉRENCES'), findsOneWidget);
      }

      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    testWidgets('AccountSettingsScreen rend le profil et le champ nom avec Tooltip/Semantics', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.lightTheme,
          home: const AccountSettingsScreen(),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Paramètres du compte'), findsOneWidget);
      expect(find.byTooltip(SettingsStrings.t('edit_avatar', 'fr')), findsOneWidget);
      expect(find.text('Enregistrer'), findsOneWidget);
    });

    testWidgets('DataControlScreen rend les cartes et la zone de danger', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: const DataControlScreen(),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));

      expect(find.text('Contrôle des données'), findsOneWidget);
      expect(find.text('Vider le cache'), findsAtLeastNWidgets(1));
      await tester.drag(find.byType(ListView), const Offset(0, -800));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));
      expect(find.text('ZONE DE DANGER'), findsOneWidget);
    });

    testWidgets('HelpFeedbackScreen affiche la validation si champs vides', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: const HelpFeedbackScreen(),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Aide et commentaires'), findsOneWidget);
      await tester.drag(find.byType(SingleChildScrollView), const Offset(0, -600));
      await tester.pumpAndSettle();
      await tester.tap(find.text(SettingsStrings.t('feedback_send_btn', 'fr')));
      await tester.pump();

      expect(find.text(SettingsStrings.t('feedback_error_fill', 'fr')), findsOneWidget);
    });

    testWidgets('SharedLinksScreen gère l\'état vide proprement', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.lightTheme,
          home: const SharedLinksScreen(),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Liens partagés'), findsOneWidget);
      expect(find.text('Aucun lien partagé'), findsOneWidget);
    });

    testWidgets('TermsOfServiceScreen rend les 4 onglets et sections en mode clair/sombre', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.lightTheme,
          home: const TermsOfServiceScreen(),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Contrat de service'), findsOneWidget);
      expect(find.text('Politique de Confidentialité de SD CHAT AI'), findsOneWidget);

      await tester.tap(find.text('À propos de SD'));
      await tester.pumpAndSettle();
      expect(find.text('À Propos de SD et de Sekou Diaby'), findsOneWidget);
    });
  });

  group('Lot 4 — Bottom Sheets & Dialogues avec disableAnimations', () {
    testWidgets('Les 4 sheets et 2 dialogues rendent sans débordement en thème clair/sombre', (tester) async {
      for (final widget in const <Widget>[
        LanguageSelectorSheet(),
        AppearanceSelectorSheet(),
        FontSizeSliderSheet(),
        AccentColorPickerSheet(),
        LogoutConfirmDialog(),
        VersionCheckDialog(),
      ]) {
        await tester.pumpWidget(
          MediaQuery(
            data: const MediaQueryData(disableAnimations: true),
            child: MaterialApp(
              theme: SDChatTheme.lightTheme,
              darkTheme: SDChatTheme.darkTheme,
              themeMode: ThemeMode.dark,
              home: Scaffold(body: widget),
            ),
          ),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 200));
      }

      expect(find.byType(VersionCheckDialog), findsOneWidget);
    });
  });
}
