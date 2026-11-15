import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'auth_service.dart';
import 'web_http_client_stub.dart'
    if (dart.library.html) 'web_http_client_web.dart';

/// Client HTTP centralisé pour SD CHAT AI :
/// - Préserve l'authentification Bearer sur Android et Admin.
/// - Active BrowserClient(withCredentials: true) et X-CSRF-Token sur Flutter Web.
/// - N'envoie jamais d'en-tête "Authorization: Bearer " vide.
/// - Tente une seule récupération du jeton CSRF sur 403 et nettoie la session Web sur 401.
class SdApiHttpClient {
  SdApiHttpClient({
    AuthService? authService,
    http.Client Function()? clientFactory,
    bool? forceWebMode,
  })  : _auth = authService ?? AuthService(),
        _clientFactory = clientFactory ?? createPlatformHttpClient,
        _isWeb = forceWebMode ?? kIsWeb;

  final AuthService _auth;
  final http.Client Function() _clientFactory;
  final bool _isWeb;

  static const Set<String> _mutatingMethods = {'POST', 'PUT', 'PATCH', 'DELETE'};

  /// Indique si une réponse 403 provient explicitement d'un rejet CSRF.
  static bool isCsrfRejectionBody(String body) {
    if (body.isEmpty) return false;
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map<String, dynamic>) {
        final detail = decoded['detail']?.toString().toLowerCase() ?? '';
        return detail.contains('csrf');
      }
    } catch (_) {}
    return body.toLowerCase().contains('csrf');
  }

  http.Client createRawClient() => _clientFactory();

  Map<String, String> buildHeaders({
    required String method,
    Map<String, String>? extraHeaders,
    bool includeJsonContentType = false,
  }) {
    final headers = <String, String>{
      'Accept': 'application/json',
      if (includeJsonContentType) 'Content-Type': 'application/json',
      ...?extraHeaders,
    };

    // Ne jamais écraser un Bearer explicite, mais ne jamais envoyer "Bearer " vide
    final token = _auth.isWebCookieSession ? null : _auth.accessToken;
    if (token != null && token.trim().isNotEmpty) {
      headers['Authorization'] = 'Bearer ${token.trim()}';
    } else {
      headers.remove('Authorization');
    }

    final upperMethod = method.toUpperCase();
    if (_isWeb &&
        _mutatingMethods.contains(upperMethod) &&
        !headers.containsKey('Authorization')) {
      final csrf = _auth.webCsrfToken;
      if (csrf != null && csrf.isNotEmpty) {
        headers['X-CSRF-Token'] = csrf;
      }
    }
    return headers;
  }

  Future<http.Response> get(
    Uri uri, {
    Map<String, String>? headers,
    Duration? timeout,
  }) async {
    return _executeRequest(
      method: 'GET',
      uri: uri,
      extraHeaders: headers,
      timeout: timeout,
    );
  }

  Future<http.Response> post(
    Uri uri, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
    Duration? timeout,
  }) async {
    return _executeRequest(
      method: 'POST',
      uri: uri,
      extraHeaders: headers,
      body: body,
      encoding: encoding,
      includeJsonContentType: headers == null || !headers.containsKey('Content-Type'),
      timeout: timeout,
    );
  }

  Future<http.Response> patch(
    Uri uri, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
    Duration? timeout,
  }) async {
    return _executeRequest(
      method: 'PATCH',
      uri: uri,
      extraHeaders: headers,
      body: body,
      encoding: encoding,
      includeJsonContentType: headers == null || !headers.containsKey('Content-Type'),
      timeout: timeout,
    );
  }

  Future<http.Response> delete(
    Uri uri, {
    Map<String, String>? headers,
    Object? body,
    Encoding? encoding,
    Duration? timeout,
  }) async {
    return _executeRequest(
      method: 'DELETE',
      uri: uri,
      extraHeaders: headers,
      body: body,
      encoding: encoding,
      timeout: timeout,
    );
  }

  Future<http.StreamedResponse> sendStreamed(
    FutureOr<http.BaseRequest> Function() requestBuilder,
  ) async {
    final initialReq = await requestBuilder();
    final upperMethod = initialReq.method.toUpperCase();
    if (_isWeb &&
        _mutatingMethods.contains(upperMethod) &&
        _auth.isWebCookieSession &&
        (_auth.webCsrfToken == null || _auth.webCsrfToken!.isEmpty)) {
      await _auth.restoreWebSession(
        clientFactory: _clientFactory,
        forceWeb: _isWeb,
      );
    }

    http.StreamedResponse response = await _sendOnce(initialReq);
    if (_isWeb &&
        response.statusCode == 403 &&
        _mutatingMethods.contains(upperMethod) &&
        _auth.isWebCookieSession) {
      final errBytes = await response.stream.toBytes();
      final errBody = utf8.decode(errBytes, allowMalformed: true);
      if (isCsrfRejectionBody(errBody)) {
        final refreshed = await _auth.restoreWebSession(
          clientFactory: _clientFactory,
          forceWeb: _isWeb,
        );
        if (refreshed) {
          response = await _sendOnce(await requestBuilder());
        } else {
          response = http.StreamedResponse(
            Stream<List<int>>.value(errBytes),
            response.statusCode,
            headers: response.headers,
            reasonPhrase: response.reasonPhrase,
            contentLength: errBytes.length,
            request: response.request,
          );
        }
      } else {
        response = http.StreamedResponse(
          Stream<List<int>>.value(errBytes),
          response.statusCode,
          headers: response.headers,
          reasonPhrase: response.reasonPhrase,
          contentLength: errBytes.length,
          request: response.request,
        );
      }
    }

    if (_isWeb && response.statusCode == 401 && _auth.isWebCookieSession) {
      _auth.handleWebUnauthorized();
    }
    return response;
  }

  Future<http.StreamedResponse> _sendOnce(http.BaseRequest req) async {
    final client = _clientFactory();
    try {
      final merged = buildHeaders(method: req.method, extraHeaders: req.headers);
      req.headers.clear();
      req.headers.addAll(merged);
      final raw = await client.send(req);
      var closed = false;
      void closeClient() {
        if (!closed) {
          closed = true;
          client.close();
        }
      }

      late final StreamSubscription<List<int>> sub;
      late final StreamController<List<int>> controller;
      controller = StreamController<List<int>>(
        onListen: () {
          sub = raw.stream.listen(
            controller.add,
            onError: controller.addError,
            onDone: () {
              closeClient();
              controller.close();
            },
            cancelOnError: false,
          );
        },
        onPause: () => sub.pause(),
        onResume: () => sub.resume(),
        onCancel: () async {
          await sub.cancel();
          closeClient();
        },
      );

      return http.StreamedResponse(
        controller.stream,
        raw.statusCode,
        contentLength: raw.contentLength,
        request: raw.request,
        headers: raw.headers,
        isRedirect: raw.isRedirect,
        persistentConnection: raw.persistentConnection,
        reasonPhrase: raw.reasonPhrase,
      );
    } catch (_) {
      client.close();
      rethrow;
    }
  }

  Future<http.Response> _executeRequest({
    required String method,
    required Uri uri,
    Map<String, String>? extraHeaders,
    Object? body,
    Encoding? encoding,
    bool includeJsonContentType = false,
    Duration? timeout,
  }) async {
    final upper = method.toUpperCase();
    if (_isWeb &&
        _mutatingMethods.contains(upper) &&
        _auth.isWebCookieSession &&
        (_auth.webCsrfToken == null || _auth.webCsrfToken!.isEmpty)) {
      await _auth.restoreWebSession(
        clientFactory: _clientFactory,
        forceWeb: _isWeb,
      );
    }

    http.Response resp = await _dispatch(
      method: upper,
      uri: uri,
      extraHeaders: extraHeaders,
      body: body,
      encoding: encoding,
      includeJsonContentType: includeJsonContentType,
      timeout: timeout,
    );

    if (_isWeb &&
        resp.statusCode == 403 &&
        isCsrfRejectionBody(resp.body) &&
        _mutatingMethods.contains(upper) &&
        _auth.isWebCookieSession) {
      final refreshed = await _auth.restoreWebSession(
        clientFactory: _clientFactory,
        forceWeb: _isWeb,
      );
      if (refreshed) {
        resp = await _dispatch(
          method: upper,
          uri: uri,
          extraHeaders: extraHeaders,
          body: body,
          encoding: encoding,
          includeJsonContentType: includeJsonContentType,
          timeout: timeout,
        );
      }
    }

    if (_isWeb && resp.statusCode == 401 && _auth.isWebCookieSession) {
      _auth.handleWebUnauthorized();
    }
    return resp;
  }

  Future<http.Response> _dispatch({
    required String method,
    required Uri uri,
    Map<String, String>? extraHeaders,
    Object? body,
    Encoding? encoding,
    bool includeJsonContentType = false,
    Duration? timeout,
  }) async {
    final client = _clientFactory();
    try {
      final headers = buildHeaders(
        method: method,
        extraHeaders: extraHeaders,
        includeJsonContentType: includeJsonContentType,
      );
      Future<http.Response> future;
      switch (method) {
        case 'GET':
          future = client.get(uri, headers: headers);
          break;
        case 'POST':
          future = client.post(uri, headers: headers, body: body, encoding: encoding);
          break;
        case 'PATCH':
          future = client.patch(uri, headers: headers, body: body, encoding: encoding);
          break;
        case 'PUT':
          future = client.put(uri, headers: headers, body: body, encoding: encoding);
          break;
        case 'DELETE':
          future = client.delete(uri, headers: headers, body: body, encoding: encoding);
          break;
        default:
          throw UnsupportedError('Méthode HTTP non supportée: $method');
      }
      return timeout != null ? await future.timeout(timeout) : await future;
    } finally {
      client.close();
    }
  }
}
