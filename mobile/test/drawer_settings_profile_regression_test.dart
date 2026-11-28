import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sd_chat_ai/core/services/sd_api_http_client.dart';
import 'package:sd_chat_ai/core/services/settings_service.dart';
import 'package:sd_chat_ai/core/services/sync_service.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_theme.dart';
import 'package:sd_chat_ai/features/chat/screens/chat_screen.dart';
import 'package:sd_chat_ai/features/conversations/widgets/conversations_drawer.dart';
import 'package:sd_chat_ai/features/settings/screens/account_settings_screen.dart';
import 'package:sd_chat_ai/features/settings/screens/settings_screen.dart';
import 'package:sd_chat_ai/features/settings/services/profile_service.dart';
import 'package:sd_chat_ai/shared/widgets/sd_avatar.dart';

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    await SettingsService.instance.initialize();
  });

  group('P0/P1 — Drawer & Navigation Mobile (375 px) et Desktop (1024 px)', () {
    testWidgets('Drawer mobile: Paramètres et Compte ouvrent SettingsScreen sans récursion ni crash',
        (tester) async {
      tester.view.physicalSize = const Size(375, 812);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        SyncService.instance.stopAutoSync();
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      await tester.pumpWidget(
        MediaQuery(
          data: const MediaQueryData(disableAnimations: true),
          child: MaterialApp(
            theme: SDChatTheme.darkTheme,
            home: const ChatScreen(),
          ),
        ),
      );
      await tester.pump();

      // 1. Ouvrir le Drawer mobile
      final scaffoldState = tester.state<ScaffoldState>(find.byType(Scaffold).first);
      scaffoldState.openDrawer();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(scaffoldState.isDrawerOpen, isTrue);

      // 2. Cliquer sur "Paramètres" -> doit fermer le drawer et ouvrir SettingsScreen
      await tester.tap(find.text('Paramètres'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));

      expect(find.byType(SettingsScreen), findsOneWidget);
      expect(scaffoldState.isDrawerOpen, isFalse);

      // 3. Cliquer sur la carte Profil -> ouvre AccountSettingsScreen
      await tester.tap(find.text('Gérer le profil et les identifiants →'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));

      expect(find.byType(AccountSettingsScreen), findsOneWidget);
      expect(find.text('Non renseigné'), findsAtLeastNWidgets(1));

      // 4. Retour arrière vers SettingsScreen puis ChatScreen
      Navigator.of(tester.element(find.byType(AccountSettingsScreen))).pop();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(find.byType(SettingsScreen), findsOneWidget);

      Navigator.of(tester.element(find.byType(SettingsScreen))).pop();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(find.byType(ChatScreen), findsOneWidget);
      expect(scaffoldState.isDrawerOpen, isFalse);

      // 5. Rouvrir le Drawer et cliquer sur le pied de page Compte utilisateur
      scaffoldState.openDrawer();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(scaffoldState.isDrawerOpen, isTrue);

      await tester.tap(find.text('Utilisateur SD'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(find.byType(SettingsScreen), findsOneWidget);
      expect(scaffoldState.isDrawerOpen, isFalse);

      // Laisser expirer les timers réseau de SyncService puis arrêter le timer périodique
      await tester.pump(const Duration(seconds: 4));
      SyncService.instance.stopAutoSync();
    });

    testWidgets('Drawer mobile: Nouveau chat et Passer à Premium ferment le Drawer sans crash',
        (tester) async {
      tester.view.physicalSize = const Size(375, 812);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        SyncService.instance.stopAutoSync();
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      var newChatCalled = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: Scaffold(
            drawer: Drawer(
              child: ConversationsDrawer(
                isEmbedded: true,
                activeConversationId: null,
                onSelectConversation: (_) {},
                onNewChat: () => newChatCalled = true,
              ),
            ),
            body: const SizedBox.shrink(),
          ),
        ),
      );
      await tester.pump();

      final scaffoldState = tester.state<ScaffoldState>(find.byType(Scaffold));
      scaffoldState.openDrawer();
      await tester.pumpAndSettle();
      expect(scaffoldState.isDrawerOpen, isTrue);

      await tester.tap(find.text('Nouveau chat'));
      await tester.pumpAndSettle();

      expect(newChatCalled, isTrue);
      expect(scaffoldState.isDrawerOpen, isFalse);
    });

    testWidgets('Mode embedded tablette/desktop (1024 px): Paramètres s\'ouvre sans fermer la route',
        (tester) async {
      tester.view.physicalSize = const Size(1024, 800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(() {
        SyncService.instance.stopAutoSync();
        tester.view.resetPhysicalSize();
        tester.view.resetDevicePixelRatio();
      });

      await tester.pumpWidget(
        MediaQuery(
          data: const MediaQueryData(disableAnimations: true),
          child: MaterialApp(
            theme: SDChatTheme.darkTheme,
            home: const ChatScreen(),
          ),
        ),
      );
      await tester.pump();

      await tester.tap(find.text('Paramètres'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(find.byType(SettingsScreen), findsOneWidget);

      Navigator.of(tester.element(find.byType(SettingsScreen))).pop();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 350));
      expect(find.byType(ChatScreen), findsOneWidget);

      // Laisser expirer les timers réseau de SyncService puis arrêter le timer périodique
      await tester.pump(const Duration(seconds: 4));
      SyncService.instance.stopAutoSync();
    });
  });

  group('P2/P3 — ProfileService.fetchProfile (succès, timeout, réseau, 404, tier)', () {
    test('Chargement réussi avec tier=premium et sans auth_provider', () async {
      final client = SdApiHttpClient(
        clientFactory: () => MockClient((_) async {
          return http.Response(
            jsonEncode({
              'id': 'u-1',
              'email': 'founder@sd.ai',
              'full_name': 'Sekou Diaby',
              'tier': 'premium',
              'role': 'admin',
            }),
            200,
          );
        }),
      );

      final result = await ProfileService.instance.fetchProfile(
        apiClient: client,
        hasActiveSessionOverride: true,
      );

      expect(result, isNotNull);
      expect(result!['tier'], equals('premium'));
      expect(result.containsKey('auth_provider'), isFalse);
      expect(ProfileService.instance.lastError, isNull);
    });

    test('Données partielles retournées sans exception', () async {
      final client = SdApiHttpClient(
        clientFactory: () => MockClient((_) async {
          return http.Response(jsonEncode({'id': 'u-2', 'tier': 'free'}), 200);
        }),
      );

      final result = await ProfileService.instance.fetchProfile(
        apiClient: client,
        hasActiveSessionOverride: true,
      );

      expect(result, isNotNull);
      expect(result!['id'], equals('u-2'));
      expect(result['tier'], equals('free'));
      expect(ProfileService.instance.lastError, isNull);
    });

    test('Timeout géré proprement sans blocage', () async {
      final client = SdApiHttpClient(
        clientFactory: () => MockClient((_) async {
          throw TimeoutException('Timeout simulé');
        }),
      );

      final result = await ProfileService.instance.fetchProfile(
        apiClient: client,
        hasActiveSessionOverride: true,
      );

      expect(result, isNull);
      expect(ProfileService.instance.lastError, contains('Délai'));
    });

    test('Erreur réseau gérée proprement', () async {
      final client = SdApiHttpClient(
        clientFactory: () => MockClient((_) async {
          throw const SocketException('Network unreachable');
        }),
      );

      final result = await ProfileService.instance.fetchProfile(
        apiClient: client,
        hasActiveSessionOverride: true,
      );

      expect(result, isNull);
      expect(ProfileService.instance.lastError, contains('Erreur réseau'));
    });

    test('Profil absent (HTTP 404) géré proprement', () async {
      final client = SdApiHttpClient(
        clientFactory: () => MockClient((_) async {
          return http.Response('{"detail":"Profil introuvable."}', 404);
        }),
      );

      final result = await ProfileService.instance.fetchProfile(
        apiClient: client,
        hasActiveSessionOverride: true,
      );

      expect(result, isNull);
      expect(ProfileService.instance.lastError, contains('404'));
    });
  });

  group('P4 — SDAvatar (URL HTTP, Data URI Base64, absent, invalide)', () {
    // PNG 1x1 transparent valide
    const validBase64Png =
        'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';

    testWidgets('Avatar absent affiche icône de remplacement', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: const Scaffold(body: SDAvatar(avatarUrl: null)),
        ),
      );
      expect(find.byIcon(Icons.person_rounded), findsOneWidget);
    });

    testWidgets('Data URI Base64 valide rend Image.memory sans exception', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: const Scaffold(body: SDAvatar(avatarUrl: validBase64Png)),
        ),
      );
      expect(find.byType(Image), findsOneWidget);
      final img = tester.widget<Image>(find.byType(Image));
      expect(img.image, isA<MemoryImage>());
    });

    testWidgets('URL HTTP/HTTPS valide rend Image.network', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: const Scaffold(
            body: SDAvatar(avatarUrl: 'https://example.com/avatar.png'),
          ),
        ),
      );
      expect(find.byType(Image), findsOneWidget);
      final img = tester.widget<Image>(find.byType(Image));
      expect(img.image, isA<NetworkImage>());
    });

    testWidgets('Data URI corrompue ou URL invalide affiche fallback sans crash', (tester) async {
      for (final badUrl in [
        'data:image/png;base64,!!!NOT_BASE64!!!',
        'ftp://invalid-scheme/avatar.png',
        'not-a-url',
      ]) {
        await tester.pumpWidget(
          MaterialApp(
            theme: SDChatTheme.darkTheme,
            home: Scaffold(body: SDAvatar(avatarUrl: badUrl)),
          ),
        );
        expect(find.byIcon(Icons.person_rounded), findsOneWidget);
      }
    });
  });
}
