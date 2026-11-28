import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:sd_chat_ai/core/services/sync_service.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_theme.dart';
import 'package:sd_chat_ai/core/theme/sd_chat_tokens.dart';
import 'package:sd_chat_ai/features/chat/screens/chat_screen.dart';
import 'package:sd_chat_ai/features/chat/widgets/attachment_view.dart';
import 'package:sd_chat_ai/features/chat/widgets/chat_input_bar.dart';
import 'package:sd_chat_ai/features/chat/widgets/empty_chat_hero.dart';
import 'package:sd_chat_ai/features/chat/widgets/message_bubble.dart';
import 'package:sd_chat_ai/features/chat/widgets/typing_indicator.dart';
import 'package:sd_chat_ai/features/conversations/widgets/conversations_drawer.dart';
import 'package:sd_chat_ai/shared/models/chat_attachment.dart';
import 'package:sd_chat_ai/shared/models/chat_message.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _BuildCountingWrapper extends StatelessWidget {
  final VoidCallback onBuild;
  final Widget child;

  const _BuildCountingWrapper({
    super.key,
    required this.onBuild,
    required this.child,
  });

  @override
  Widget build(BuildContext context) {
    onBuild();
    return child;
  }
}

void main() {
  setUpAll(() {
    GoogleFonts.config.allowRuntimeFetching = false;
  });

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  group('Lot 2 — Thèmes Sombre & Clair + Responsive ChatScreen', () {
    testWidgets('ChatScreen rend en thème sombre et clair et s\'adapte à 375, 768 et 1280 px', (tester) async {
      for (final width in [375.0, 768.0, 1280.0]) {
        tester.view.physicalSize = Size(width, 900);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(() {
          SyncService().stopAutoSync();
          tester.view.resetPhysicalSize();
          tester.view.resetDevicePixelRatio();
        });

        final mode = width == 768.0 ? ThemeMode.light : ThemeMode.dark;
        await tester.pumpWidget(
          MaterialApp(
            theme: SDChatTheme.lightTheme,
            darkTheme: SDChatTheme.darkTheme,
            themeMode: mode,
            home: const ChatScreen(),
          ),
        );
        await tester.pump(const Duration(seconds: 2));

        expect(find.byType(EmptyChatHero), findsOneWidget);
        expect(find.byType(ChatInputBar), findsOneWidget);

        if (width >= SDBreakpoints.tablet) {
          expect(find.byType(ConversationsDrawer), findsOneWidget);
        } else {
          expect(find.byTooltip('Open navigation menu'), findsOneWidget);
        }
      }
      SyncService().stopAutoSync();
    });
  });

  group('Lot 2 — Composants conversationnels & Semantics', () {
    testWidgets('EmptyChatHero déclenche onSelectPrompt et expose le contenu', (tester) async {
      String? selected;
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.lightTheme,
          home: Scaffold(
            body: EmptyChatHero(onSelectPrompt: (p) => selected = p),
          ),
        ),
      );

      expect(find.text('Que souhaitez-vous explorer ?'), findsOneWidget);
      await tester.tap(find.text('Explique un concept complexe'));
      expect(selected, isNotNull);
      expect(selected!.isNotEmpty, isTrue);
    });

    testWidgets('MessageBubble rend utilisateur, assistant Markdown/code et Semantics', (tester) async {
      final semantics = tester.ensureSemantics();

      final userMsg = ChatMessage(
        id: 'u1',
        conversationId: 'c1',
        userId: 'usr',
        role: MessageRole.user,
        content: 'Bonjour SD',
        createdAt: DateTime(2026, 11, 18),
      );
      final aiMsg = ChatMessage(
        id: 'a1',
        conversationId: 'c1',
        userId: 'usr',
        role: MessageRole.assistant,
        content: 'Voici du code :\n```dart\nprint("ok");\n```',
        createdAt: DateTime(2026, 11, 18),
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: Scaffold(
            body: ListView(
              children: [
                MessageBubble(message: userMsg, onEdit: (_) {}),
                MessageBubble(message: aiMsg),
              ],
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 300));

      expect(find.text('Bonjour SD'), findsOneWidget);
      expect(find.text('DART'), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('Modifier le message')), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('Copier le message')), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('Copier la réponse')), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('Copier le code')), findsOneWidget);
      semantics.dispose();
    });

    testWidgets('ChatInputBar gère saisie, envoi, génération et arrêt avec Semantics', (tester) async {
      String? sentText;
      var stopped = false;
      final streamingNotifier = ValueNotifier<bool>(false);

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: Scaffold(
            body: ValueListenableBuilder<bool>(
              valueListenable: streamingNotifier,
              builder: (context, streaming, _) {
                return ChatInputBar(
                  onSend: (text, _) => sentText = text,
                  isStreaming: streaming,
                  onStop: () => stopped = true,
                );
              },
            ),
          ),
        ),
      );

      expect(find.bySemanticsLabel('Joindre une image ou un fichier texte'), findsOneWidget);
      expect(find.bySemanticsLabel('Activer la dictée vocale'), findsOneWidget);
      expect(find.bySemanticsLabel('Envoyer le message'), findsOneWidget);

      await tester.enterText(find.byType(TextField), 'Test prompt');
      await tester.pump();
      await tester.tap(find.byTooltip('Envoyer'));
      await tester.pump();
      expect(sentText, 'Test prompt');

      // État streaming : bouton Arrêter visible et fonctionnel
      streamingNotifier.value = true;
      await tester.pump();

      expect(find.bySemanticsLabel('Arrêter la génération'), findsOneWidget);
      await tester.tap(find.byTooltip('Arrêter la génération'));
      await tester.pump();
      expect(stopped, isTrue);

      streamingNotifier.dispose();
    });

    testWidgets('MessageAttachmentsView affiche une pièce jointe document texte', (tester) async {
      final docAtt = ChatAttachment(
        id: 'att-1',
        userId: 'usr-1',
        fileName: 'architecture.md',
        fileType: 'text/markdown',
        mimeType: 'text/markdown',
        fileSizeBytes: 2048,
        storagePath: 'usr-1/architecture.md',
        createdAt: DateTime(2026, 11, 18),
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.lightTheme,
          home: Scaffold(
            body: MessageAttachmentsView(attachments: [docAtt], isUser: true),
          ),
        ),
      );

      expect(find.text('architecture.md'), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('Ouvrir le document architecture.md')), findsOneWidget);
    });

    testWidgets('ConversationsDrawer fonctionne en mode embarqué et déclenche onNewChat', (tester) async {
      var newChatCalled = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: Scaffold(
            body: SizedBox(
              width: 288,
              child: ConversationsDrawer(
                isEmbedded: true,
                activeConversationId: null,
                onSelectConversation: (_) {},
                onNewChat: () => newChatCalled = true,
              ),
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 50));

      expect(find.text('Nouveau chat'), findsOneWidget);
      await tester.tap(find.text('Nouveau chat'));
      expect(newChatCalled, isTrue);
    });
  });

  group('Lot 2 — Isolation SSE et non-reconstruction des messages précédents', () {
    testWidgets('ValueListenableBuilder met à jour la bulle active sans reconstruire les bulles précédentes', (tester) async {
      var prevBuildCount = 0;
      final streamNotifier = ValueNotifier<String>('');

      final prevMsg = ChatMessage(
        id: 'prev-1',
        conversationId: 'c1',
        userId: 'u',
        role: MessageRole.user,
        content: 'Question précédente figée',
        createdAt: DateTime(2026, 11, 18),
      );
      final activeMsg = ChatMessage(
        id: 'active-1',
        conversationId: 'c1',
        userId: 'u',
        role: MessageRole.assistant,
        content: '',
        createdAt: DateTime(2026, 11, 18),
        isStreaming: true,
      );

      await tester.pumpWidget(
        MaterialApp(
          theme: SDChatTheme.darkTheme,
          home: Scaffold(
            body: ListView(
              children: [
                _BuildCountingWrapper(
                  key: const ValueKey('prev-1'),
                  onBuild: () => prevBuildCount++,
                  child: MessageBubble(message: prevMsg),
                ),
                ValueListenableBuilder<String>(
                  key: const ValueKey('active-1'),
                  valueListenable: streamNotifier,
                  builder: (context, streamedText, _) {
                    if (streamedText.isEmpty && activeMsg.isStreaming) {
                      return const RepaintBoundary(child: TypingIndicator());
                    }
                    return RepaintBoundary(
                      child: MessageBubble(
                        message: activeMsg,
                        contentOverride: streamedText,
                      ),
                    );
                  },
                ),
              ],
            ),
          ),
        ),
      );

      expect(prevBuildCount, 1);
      expect(find.byType(TypingIndicator), findsOneWidget);

      // Simulation de 3 tokens SSE successifs
      streamNotifier.value = 'Bonjour';
      await tester.pump();
      expect(find.text('Bonjour'), findsOneWidget);
      expect(prevBuildCount, 1);

      streamNotifier.value = 'Bonjour Sekou';
      await tester.pump();
      expect(find.text('Bonjour Sekou'), findsOneWidget);
      expect(prevBuildCount, 1);

      streamNotifier.value = 'Bonjour Sekou, prêt.';
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.text('Bonjour Sekou, prêt.'), findsOneWidget);
      expect(prevBuildCount, 1, reason: 'Le message précédent ne doit pas être reconstruit pendant le streaming');

      streamNotifier.dispose();
    });
  });
}
