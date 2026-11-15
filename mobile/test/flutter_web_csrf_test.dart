import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sd_chat_ai/core/services/auth_service.dart';
import 'package:sd_chat_ai/core/services/chat_api_service.dart';
import 'package:sd_chat_ai/core/services/sd_api_http_client.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    await AuthService().signOut();
  });

  test('restoreWebSession stocke le jeton CSRF uniquement en mémoire sans JWT', () async {
    final auth = AuthService();
    final restored = await auth.restoreWebSession(
      forceWeb: true,
      clientFactory: () => MockClient((request) async {
        expect(request.url.path, endsWith('/v1/auth/sd-id/session'));
        expect(request.headers.containsKey('Authorization'), isFalse);
        return http.Response(
          jsonEncode({
            'authenticated': true,
            'user': {
              'id': 'web-u-1',
              'email': 'web@sd.ai',
              'full_name': 'Web User',
              'role': 'authenticated',
              'tier': 'free',
            },
            'csrf_token': 'nonce123.sig456',
          }),
          200,
        );
      }),
    );

    expect(restored, isTrue);
    expect(auth.isAuthenticated, isTrue);
    expect(auth.isWebCookieSession, isTrue);
    expect(auth.webCsrfToken, 'nonce123.sig456');
    expect(auth.accessToken, isNull);

    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getKeys(), isEmpty);
  });

  test('SdApiHttpClient Web injecte X-CSRF-Token, évite Bearer vide et retente 1 fois sur 403', () async {
    final auth = AuthService();
    await auth.restoreWebSession(
      forceWeb: true,
      clientFactory: () => MockClient((request) async {
        return http.Response(
          jsonEncode({
            'authenticated': true,
            'user': {'id': 'web-u-2', 'email': 'u2@sd.ai', 'full_name': 'U2'},
            'csrf_token': 'old.csrf',
          }),
          200,
        );
      }),
    );

    int postCalls = 0;
    final apiClient = SdApiHttpClient(
      authService: auth,
      forceWebMode: true,
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/v1/auth/sd-id/session')) {
          return http.Response(
            jsonEncode({
              'authenticated': true,
              'user': {'id': 'web-u-2', 'email': 'u2@sd.ai', 'full_name': 'U2'},
              'csrf_token': 'fresh.csrf',
            }),
            200,
          );
        }
        postCalls++;
        expect(request.headers.containsKey('Authorization'), isFalse);
        if (postCalls == 1) {
          expect(request.headers['X-CSRF-Token'], 'old.csrf');
          return http.Response(jsonEncode({'detail': 'CSRF expired'}), 403);
        }
        expect(request.headers['X-CSRF-Token'], 'fresh.csrf');
        return http.Response(jsonEncode({'id': 'conv-1'}), 201);
      }),
    );

    final resp = await apiClient.post(
      Uri.parse('https://sd-chat-ai-backend-preview.onrender.com/api/v1/conversations'),
      body: jsonEncode({'title': 'Test'}),
    );

    expect(resp.statusCode, 201);
    expect(postCalls, 2);
    expect(auth.webCsrfToken, 'fresh.csrf');
  });

  test('SdApiHttpClient Web nettoie la session sur 401 et signOut appelle /sd-id/logout avec CSRF', () async {
    final auth = AuthService();
    await auth.restoreWebSession(
      forceWeb: true,
      clientFactory: () => MockClient((request) async {
        return http.Response(
          jsonEncode({
            'authenticated': true,
            'user': {'id': 'web-u-3', 'email': 'u3@sd.ai', 'full_name': 'U3'},
            'csrf_token': 'logout.csrf',
          }),
          200,
        );
      }),
    );

    String? logoutCsrfHeader;
    await auth.signOut(
      forceWeb: true,
      clientFactory: () => MockClient((request) async {
        expect(request.url.path, endsWith('/v1/auth/sd-id/logout'));
        logoutCsrfHeader = request.headers['X-CSRF-Token'];
        expect(request.headers.containsKey('Authorization'), isFalse);
        return http.Response(jsonEncode({'status': 'success'}), 200);
      }),
    );

    expect(logoutCsrfHeader, 'logout.csrf');
    expect(auth.isAuthenticated, isFalse);
    expect(auth.webCsrfToken, isNull);
    expect(auth.isWebCookieSession, isFalse);

    // Vérifier aussi le nettoyage sur 401
    await auth.restoreWebSession(
      forceWeb: true,
      clientFactory: () => MockClient((request) async => http.Response(
            jsonEncode({
              'authenticated': true,
              'user': {'id': 'web-u-4', 'email': 'u4@sd.ai', 'full_name': 'U4'},
              'csrf_token': 'tok.401',
            }),
            200,
          )),
    );
    final apiClient = SdApiHttpClient(
      authService: auth,
      forceWebMode: true,
      clientFactory: () => MockClient((request) async => http.Response('Unauthorized', 401)),
    );
    final r401 = await apiClient.get(
      Uri.parse('https://sd-chat-ai-backend-preview.onrender.com/api/v1/conversations'),
    );
    expect(r401.statusCode, 401);
    expect(auth.isAuthenticated, isFalse);
    expect(auth.webCsrfToken, isNull);
  });

  test('Mode Android Bearer envoie Authorization sans X-CSRF-Token', () async {
    final auth = AuthService();
    await auth.signInDevMode(id: 'android-u-1');
    final apiClient = SdApiHttpClient(
      authService: auth,
      forceWebMode: false,
      clientFactory: () => MockClient((request) async {
        expect(request.headers['Authorization'], 'Bearer dev-token-android-u-1');
        expect(request.headers.containsKey('X-CSRF-Token'), isFalse);
        return http.Response(jsonEncode({'id': 'conv-a1'}), 201);
      }),
    );

    final resp = await apiClient.post(
      Uri.parse('https://sd-chat-ai-backend-preview.onrender.com/api/v1/conversations'),
      body: jsonEncode({'title': 'Android'}),
    );
    expect(resp.statusCode, 201);
  });

  test('403 métier ne déclenche aucun retry ni restauration CSRF (HTTP & stream)', () async {
    final auth = AuthService();
    await auth.restoreWebSession(
      forceWeb: true,
      clientFactory: () => MockClient((request) async => http.Response(
            jsonEncode({
              'authenticated': true,
              'user': {'id': 'web-u-5', 'email': 'u5@sd.ai', 'full_name': 'U5'},
              'csrf_token': 'keep.csrf',
            }),
            200,
          )),
    );

    int postCalls = 0;
    int streamCalls = 0;
    int sessionCalls = 0;
    final apiClient = SdApiHttpClient(
      authService: auth,
      forceWebMode: true,
      clientFactory: () => MockClient((request) async {
        if (request.url.path.endsWith('/v1/auth/sd-id/session')) {
          sessionCalls++;
          return http.Response('{}', 200);
        }
        if (request.url.path.endsWith('/v1/chat/stream')) {
          streamCalls++;
          return http.Response(
            jsonEncode({'detail': 'Compte suspendu par l administration.'}),
            403,
          );
        }
        postCalls++;
        return http.Response(
          jsonEncode({'detail': 'Accès refusé à cette ressource.'}),
          403,
        );
      }),
    );

    final rHttp = await apiClient.post(
      Uri.parse('https://sd-chat-ai-backend-preview.onrender.com/api/v1/conversations'),
      body: jsonEncode({'title': 'Blocked'}),
    );
    expect(rHttp.statusCode, 403);
    expect(jsonDecode(rHttp.body)['detail'], 'Accès refusé à cette ressource.');
    expect(postCalls, 1);
    expect(sessionCalls, 0);

    final streamed = await apiClient.sendStreamed(
      () => http.Request(
        'POST',
        Uri.parse('https://sd-chat-ai-backend-preview.onrender.com/api/v1/chat/stream'),
      )..body = jsonEncode({'content': 'hi'}),
    );
    final streamBody = await streamed.stream.bytesToString();
    expect(streamed.statusCode, 403);
    expect(jsonDecode(streamBody)['detail'], 'Compte suspendu par l administration.');
    expect(streamCalls, 1);
    expect(sessionCalls, 0);
  });

  test('uploadAttachment Web (fromBytes) et Android (fromPath) + téléchargement pièce jointe', () async {
    final auth = AuthService();
    await auth.restoreWebSession(
      forceWeb: true,
      clientFactory: () => MockClient((request) async => http.Response(
            jsonEncode({
              'authenticated': true,
              'user': {'id': 'web-u-6', 'email': 'u6@sd.ai', 'full_name': 'U6'},
              'csrf_token': 'upload.csrf',
            }),
            200,
          )),
    );

    final webClient = SdApiHttpClient(
      authService: auth,
      forceWebMode: true,
      clientFactory: () => MockClient((request) async {
        if (request.method == 'POST') {
          expect(request.headers['X-CSRF-Token'], 'upload.csrf');
          expect(request.headers.containsKey('Authorization'), isFalse);
          expect(request.body, contains('filename="note.txt"'));
          expect(request.body, contains('text/plain'));
          expect(request.body, contains('hello web'));
          return http.Response(
            jsonEncode({
              'id': 'att-web-1',
              'user_id': 'web-u-6',
              'file_name': 'note.txt',
              'file_type': 'text',
              'storage_path': 'web-u-6/note.txt',
              'mime_type': 'text/plain',
              'file_size_bytes': 9,
              'created_at': '2026-01-01T00:00:00Z',
            }),
            201,
          );
        }
        expect(request.headers.containsKey('Authorization'), isFalse);
        return http.Response('hello web', 200);
      }),
    );

    final uploadedWeb = await ChatApiService().uploadAttachment(
      filePath: '',
      fileName: 'note.txt',
      fileBytes: Uint8List.fromList(utf8.encode('hello web')),
      mimeType: 'text/plain',
      forceWebMode: true,
      apiClient: webClient,
    );
    expect(uploadedWeb, isNotNull);
    expect(uploadedWeb!.id, 'att-web-1');

    final dlWeb = await webClient.get(
      Uri.parse('https://sd-chat-ai-backend-preview.onrender.com/api/v1/attachments/att-web-1/raw'),
    );
    expect(dlWeb.statusCode, 200);
    expect(dlWeb.body, 'hello web');

    // Mode Android fromPath
    await auth.signInDevMode(id: 'android-u-2');
    final tmpDir = await Directory.systemTemp.createTemp('sd_att_test_');
    final tmpFile = File('${tmpDir.path}/android_note.txt');
    await tmpFile.writeAsString('hello android');
    try {
      final androidClient = SdApiHttpClient(
        authService: auth,
        forceWebMode: false,
        clientFactory: () => MockClient((request) async {
          expect(request.headers['Authorization'], 'Bearer dev-token-android-u-2');
          expect(request.headers.containsKey('X-CSRF-Token'), isFalse);
          expect(request.body, contains('filename="android_note.txt"'));
          expect(request.body, contains('hello android'));
          return http.Response(
            jsonEncode({
              'id': 'att-and-1',
              'user_id': 'android-u-2',
              'file_name': 'android_note.txt',
              'file_type': 'text',
              'storage_path': 'android-u-2/android_note.txt',
              'mime_type': 'text/plain',
              'file_size_bytes': 13,
              'created_at': '2026-01-01T00:00:00Z',
            }),
            201,
          );
        }),
      );

      final uploadedAndroid = await ChatApiService().uploadAttachment(
        filePath: tmpFile.path,
        fileName: 'android_note.txt',
        mimeType: 'text/plain',
        forceWebMode: false,
        apiClient: androidClient,
      );
      expect(uploadedAndroid, isNotNull);
      expect(uploadedAndroid!.id, 'att-and-1');
    } finally {
      await tmpDir.delete(recursive: true);
    }
  });

  test('uploadAttachment Web gère image bytes, octets absents et fermeture propre du client HTTP', () async {
    final auth = AuthService();
    await auth.restoreWebSession(
      forceWeb: true,
      clientFactory: () => MockClient((request) async => http.Response(
            jsonEncode({
              'authenticated': true,
              'user': {'id': 'web-u-7', 'email': 'u7@sd.ai', 'full_name': 'U7'},
              'csrf_token': 'img.csrf',
            }),
            200,
          )),
    );

    bool clientClosed = false;
    final trackingClient = _TrackingHttpClient(
      MockClient((request) async {
        expect(request.headers['X-CSRF-Token'], 'img.csrf');
        final decodedBody = utf8.decode(request.bodyBytes, allowMalformed: true);
        expect(decodedBody, contains('filename="photo.png"'));
        expect(decodedBody, contains('image/png'));
        return http.Response(
          jsonEncode({
            'id': 'att-img-1',
            'user_id': 'web-u-7',
            'file_name': 'photo.png',
            'file_type': 'image',
            'storage_path': 'web-u-7/photo.png',
            'mime_type': 'image/png',
            'file_size_bytes': 4,
            'created_at': '2026-01-01T00:00:00Z',
          }),
          201,
        );
      }),
      onClose: () => clientClosed = true,
    );

    final webClient = SdApiHttpClient(
      authService: auth,
      forceWebMode: true,
      clientFactory: () => trackingClient,
    );

    // 1. Octets image transmis sans chemin local + fermeture client après lecture complète
    final uploadedImg = await ChatApiService().uploadAttachment(
      filePath: '',
      fileName: 'photo.png',
      fileBytes: Uint8List.fromList([137, 80, 78, 71]),
      mimeType: 'image/png',
      forceWebMode: true,
      apiClient: webClient,
    );
    expect(uploadedImg, isNotNull);
    expect(uploadedImg!.fileName, 'photo.png');
    expect(clientClosed, isTrue);

    // 2. Octets absents sur Web -> Exception explicite
    await expectLater(
      ChatApiService().uploadAttachment(
        filePath: '',
        fileName: 'empty.txt',
        fileBytes: null,
        mimeType: 'text/plain',
        forceWebMode: true,
        apiClient: webClient,
      ),
      throwsA(isA<Exception>()),
    );
  });
}

class _TrackingHttpClient extends http.BaseClient {
  _TrackingHttpClient(this._inner, {required this.onClose});
  final http.Client _inner;
  final void Function() onClose;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) => _inner.send(request);

  @override
  void close() {
    onClose();
    _inner.close();
  }
}
