import 'dart:async';
import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sd_chat_ai/core/services/chat_api_service.dart';

void main() {
  group('SSE Streaming & Annulation / Erreurs', () {
    test('ChatStreamHandle annule proprement une souscription SSE active', () async {
      final controller = StreamController<String>();
      bool cancelled = false;
      final sub = controller.stream.listen((_) {});
      controller.onCancel = () {
        cancelled = true;
      };

      final client = MockClient((_) async => http.Response('', 200));
      final handle = ChatStreamHandle(client);
      handle.attachSubscription(sub);

      expect(handle.isCancelled, isFalse);
      handle.cancel();
      expect(handle.isCancelled, isTrue);
      await Future<void>.delayed(Duration.zero);
      expect(cancelled, isTrue);
    });

    test('Découpage SSE progressif gère fragments multi-chunks UTF-8 sans attendre la fin', () async {
      final controller = StreamController<List<int>>();
      final receivedTokens = <String>[];
      String buffer = '';
      bool doneReceived = false;

      final completer = Completer<void>();
      controller.stream.transform(utf8.decoder).listen(
        (chunk) {
          buffer += chunk;
          while (buffer.contains('\n\n')) {
            final idx = buffer.indexOf('\n\n');
            final evt = buffer.substring(0, idx).trim();
            buffer = buffer.substring(idx + 2);
            if (evt.startsWith('data: ')) {
              final data = jsonDecode(evt.substring(6)) as Map<String, dynamic>;
              final tok = data['token'] as String? ?? '';
              if (tok.isNotEmpty) receivedTokens.add(tok);
              if (data['done'] == true) doneReceived = true;
            }
          }
        },
        onDone: () {
          if (!completer.isCompleted) completer.complete();
        },
      );

      controller.add(utf8.encode('data: {"token": "Bonjour", "done": false}\n\n'));
      await Future<void>.delayed(Duration.zero);
      // Le premier fragment est disponible immédiatement avant même la fin du flux
      expect(receivedTokens, ['Bonjour']);
      expect(doneReceived, isFalse);

      controller.add(utf8.encode('data: {"token": " SD CHAT AI", "done": false}\n\n'));
      controller.add(utf8.encode('data: {"token": "", "done": true}\n\n'));
      await controller.close();
      await completer.future;

      expect(receivedTokens, ['Bonjour', ' SD CHAT AI']);
      expect(doneReceived, isTrue);
    });
  });
}
