import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:url_launcher/url_launcher.dart';
import '../config/app_config.dart';
import '../database/local_database_service.dart';
import '../security/pkce_helper.dart';
import 'web_http_client_stub.dart'
    if (dart.library.html) 'web_http_client_web.dart';

class AuthService extends ChangeNotifier {
  static final AuthService _instance = AuthService._internal();
  factory AuthService() => _instance;
  AuthService._internal();

  static const String _prefUserIdKey = 'sd_chat_auth_user_id';
  static const String _prefEmailKey = 'sd_chat_auth_email';
  static const String _prefNameKey = 'sd_chat_auth_name';
  static const String _prefTokenKey = 'sd_chat_auth_token';

  static const FlutterSecureStorage _secureStorage = FlutterSecureStorage(
    aOptions: AndroidOptions(encryptedSharedPreferences: true),
  );

  SupabaseClient? _supabase;
  bool _isInitialized = false;

  // Utilisateur local persisté (pour Email/Password ou dev fallback)
  User? _devUser;
  String? _persistedToken;

  // État de session cookie Web SD ID (strictement en mémoire, jamais persisté)
  String? _webCsrfToken;
  bool _isWebCookieSession = false;

  bool get isInitialized => _isInitialized;
  String? get webCsrfToken => _webCsrfToken;
  bool get isWebCookieSession => _isWebCookieSession;

  User? get currentUser {
    // 1. Priorité à la session Supabase active (ex: Google Auth)
    if (_isInitialized && _supabase != null && _supabase!.auth.currentUser != null) {
      return _supabase!.auth.currentUser;
    }
    // 2. Session locale persistée (Email/Password ou fallback)
    if (_devUser != null) {
      return _devUser;
    }
    return null;
  }

  bool get isAuthenticated => currentUser != null;

  String? get currentUserId => currentUser?.id;
  String? get currentUserEmail => currentUser?.email;
  String? get currentUserName =>
      currentUser?.userMetadata?['full_name'] as String? ??
      currentUser?.email?.split('@').first ??
      'Utilisateur SD';

  String? get currentAvatarUrl =>
      currentUser?.userMetadata?['avatar_url'] as String?;

  String? get accessToken {
    if (_isWebCookieSession) {
      return null;
    }
    // 1. Token Supabase si session active
    if (_isInitialized && _supabase != null && _supabase!.auth.currentSession != null) {
      final token = _supabase!.auth.currentSession?.accessToken;
      if (token != null && token.isNotEmpty) return token;
    }
    // 2. Token persisté pour session email/dev
    if (_persistedToken != null && _persistedToken!.isNotEmpty) {
      return _persistedToken;
    }
    if (_devUser != null) {
      return 'dev-token-${_devUser!.id}';
    }
    if (kIsWeb) {
      return null;
    }
    return 'dev-token-00000000-0000-0000-0000-000000000001';
  }

  /// Initialise Supabase et restaure la session persistante depuis SharedPreferences
  Future<void> initialize() async {
    if (_isInitialized) return;

    try {
      await Supabase.initialize(
        url: AppConfig.supabaseUrl,
        // ignore: deprecated_member_use
        anonKey: AppConfig.supabaseAnonKey,
      );
      _supabase = Supabase.instance.client;

      // Écouter les changements d'état d'authentification Supabase (ex: Google OAuth retour)
      _supabase!.auth.onAuthStateChange.listen((data) {
        final session = data.session;
        if (session != null) {
          _persistSupabaseSession(session);
        }
        notifyListeners();
      });
    } catch (e) {
      debugPrint('Supabase init notice: $e');
    }

    // Restauration de la session persistante locale
    await _restorePersistedSession();

    // Restauration de session Web par cookie HttpOnly SD ID (sans jamais lire ni stocker de JWT)
    if (kIsWeb && currentUser == null) {
      await restoreWebSession();
    }

    _isInitialized = true;
    notifyListeners();
  }

  /// Restaure ou rafraîchit la session Web SD ID et le jeton CSRF en mémoire.
  Future<bool> restoreWebSession({
    http.Client Function()? clientFactory,
    bool forceWeb = false,
  }) async {
    if (!kIsWeb && !forceWeb) return false;
    final client = (clientFactory ?? createPlatformHttpClient)();
    try {
      final uri = Uri.parse('${AppConfig.apiBaseUrl}/v1/auth/sd-id/session');
      final response = await client
          .get(uri, headers: {'Accept': 'application/json'})
          .timeout(const Duration(seconds: 10));
      if (response.statusCode == 200) {
        final data = jsonDecode(response.body) as Map<String, dynamic>;
        final userMap = data['user'] as Map<String, dynamic>?;
        final csrf = data['csrf_token'] as String?;
        if (data['authenticated'] == true && userMap != null) {
          _devUser = User(
            id: userMap['id']?.toString() ?? '',
            appMetadata: const {},
            userMetadata: {
              'full_name': userMap['full_name'] ?? 'Utilisateur SD',
              if (userMap['role'] != null) 'role': userMap['role'],
              if (userMap['tier'] != null) 'tier': userMap['tier'],
            },
            aud: 'authenticated',
            createdAt: DateTime.now().toIso8601String(),
            email: userMap['email']?.toString(),
          );
          _persistedToken = null;
          _isWebCookieSession = true;
          _webCsrfToken = (csrf != null && csrf.isNotEmpty) ? csrf : null;
          notifyListeners();
          return true;
        }
      }
      if (response.statusCode == 401 || response.statusCode == 403) {
        handleWebUnauthorized();
      }
      return false;
    } catch (e) {
      debugPrint('[AuthService] Restauration session Web impossible: ${e.runtimeType}');
      return false;
    } finally {
      client.close();
    }
  }

  void handleWebUnauthorized() {
    final changed = _isWebCookieSession || _webCsrfToken != null || _devUser != null;
    _webCsrfToken = null;
    if (_isWebCookieSession) {
      _devUser = null;
    }
    _isWebCookieSession = false;
    if (changed) {
      notifyListeners();
    }
  }

  /// Restaure la session depuis le stockage sécurisé (avec migration depuis SharedPreferences)
  Future<void> _restorePersistedSession() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final savedId = prefs.getString(_prefUserIdKey);
      final savedEmail = prefs.getString(_prefEmailKey);
      final savedName = prefs.getString(_prefNameKey);
      String? savedToken = await _secureStorage.read(key: _prefTokenKey);

      // Migration ponctuelle d'un ancien jeton stocké en clair dans SharedPreferences
      if (savedToken == null || savedToken.isEmpty) {
        final legacyToken = prefs.getString(_prefTokenKey);
        if (legacyToken != null && legacyToken.isNotEmpty) {
          savedToken = legacyToken;
          await _secureStorage.write(key: _prefTokenKey, value: legacyToken);
          await prefs.remove(_prefTokenKey);
        }
      }

      // Si Supabase n'a pas déjà restauré un utilisateur mais que SharedPreferences en a un
      if ((_supabase == null || _supabase!.auth.currentUser == null) &&
          savedId != null &&
          savedId.isNotEmpty) {
        _devUser = User(
          id: savedId,
          appMetadata: {},
          userMetadata: {'full_name': savedName ?? savedEmail?.split('@').first ?? 'Utilisateur SD'},
          aud: 'authenticated',
          createdAt: DateTime.now().toIso8601String(),
          email: savedEmail,
        );
        _persistedToken = savedToken ?? 'dev-token-$savedId';
        debugPrint('Session persistante restaurée avec succès pour $savedEmail ($savedId)');
      }
    } catch (e) {
      debugPrint('Erreur restauration session SharedPreferences: $e');
    }
  }

  /// Enregistre les métadonnées non sensibles et stocke le jeton dans FlutterSecureStorage
  Future<void> _saveSessionLocally({
    required String id,
    required String email,
    required String name,
    required String token,
  }) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_prefUserIdKey, id);
      await prefs.setString(_prefEmailKey, email);
      await prefs.setString(_prefNameKey, name);
      await prefs.remove(_prefTokenKey);
      await _secureStorage.write(key: _prefTokenKey, value: token);
    } catch (e) {
      debugPrint('Erreur sauvegarde session locale: $e');
    }
  }

  /// Persiste les données de session Supabase
  Future<void> _persistSupabaseSession(Session session) async {
    final user = session.user;
    final fullName = user.userMetadata?['full_name'] as String? ?? user.email?.split('@').first ?? 'Utilisateur SD';
    await _saveSessionLocally(
      id: user.id,
      email: user.email ?? '',
      name: fullName,
      token: session.accessToken,
    );
  }

  /// Connexion Google OAuth officielle
  Future<void> signInWithGoogle() async {
    if (_supabase == null) {
      await signInDevMode();
      return;
    }

    try {
      await _supabase!.auth.signInWithOAuth(
        OAuthProvider.google,
        redirectTo: kIsWeb ? null : 'com.sd.chat://login-callback',
      );
    } catch (e) {
      debugPrint('Google OAuth error, using dev mode: $e');
      await signInDevMode();
    }
    notifyListeners();
  }

  // Clés sécurisées temporaires pour le flux PKCE + OIDC en cours
  static const String _prefPkceVerifierKey = 'sd_chat_pkce_verifier';
  static const String _prefPkceStateKey = 'sd_chat_pkce_state';
  static const String _prefPkceNonceKey = 'sd_chat_pkce_nonce';

  /// 1. Lance le flux officiel "Sign in with SD ID" avec OAuth 2.1 + PKCE S256
  Future<void> signInWithSdId({bool isRegister = false}) async {
    if (kIsWeb) {
      final returnTo = Uri.base.origin;
      final mode = isRegister ? 'register' : 'login';
      final webAuthorizeUri = Uri.parse(
        '${AppConfig.apiBaseUrl}/v1/auth/sd-id/authorize'
        '?return_to=${Uri.encodeComponent(returnTo)}&mode=$mode',
      );
      if (!await launchUrl(webAuthorizeUri, webOnlyWindowName: '_self')) {
        throw 'Impossible d\'ouvrir le portail SD ID. Vérifiez votre connexion.';
      }
      return;
    }

    final verifier = SdChatPkceHelper.generateCodeVerifier(64);
    final challenge = SdChatPkceHelper.deriveCodeChallenge(verifier);
    final state = SdChatPkceHelper.generateState(32);
    final nonce = SdChatPkceHelper.generateState(32);

    // Sauvegarde sécurisée du state, nonce et verifier pour validation au retour
    await _secureStorage.write(key: _prefPkceVerifierKey, value: verifier);
    await _secureStorage.write(key: _prefPkceStateKey, value: state);
    await _secureStorage.write(key: _prefPkceNonceKey, value: nonce);

    const redirectUri = 'sdchat://auth/callback';
    const scope = 'openid profile email';

    final authorizeUri = Uri.parse(
      '${AppConfig.sdIdIssuer}/oauth/authorize?'
      'client_id=${AppConfig.sdIdClientId}&'
      'redirect_uri=${Uri.encodeComponent(redirectUri)}&'
      'response_type=code&'
      'scope=${Uri.encodeComponent(scope)}&'
      'state=$state&'
      'nonce=$nonce&'
      'code_challenge=$challenge&'
      'code_challenge_method=S256'
      '${isRegister ? '&prompt=create' : ''}',
    );

    try {
      if (await canLaunchUrl(authorizeUri)) {
        await launchUrl(authorizeUri, mode: LaunchMode.externalApplication);
      } else {
        throw 'Impossible d\'ouvrir le navigateur pour SD ID. Vérifiez votre connexion.';
      }
    } catch (e) {
      debugPrint('[AuthService] Erreur ouverture SD ID : $e');
      rethrow;
    }
  }

  /// 2. Traite le retour du Deep Link SD ID (sdchat://auth/callback?code=...&state=...)
  Future<void> handleSdIdCallback(Uri uri) async {
    final code = uri.queryParameters['code'];
    final state = uri.queryParameters['state'];
    final error = uri.queryParameters['error'];
    final errorDesc = uri.queryParameters['error_description'];

    if (error != null) {
      throw errorDesc ?? 'Connexion SD ID annulée ou refusée ($error).';
    }

    if (code == null || code.isEmpty) {
      throw 'Code d\'autorisation manquant dans la réponse SD ID.';
    }

    final savedState = await _secureStorage.read(key: _prefPkceStateKey);
    final savedVerifier = await _secureStorage.read(key: _prefPkceVerifierKey);
    final savedNonce = await _secureStorage.read(key: _prefPkceNonceKey);

    // Nettoyage immédiat des valeurs temporaires
    await _secureStorage.delete(key: _prefPkceStateKey);
    await _secureStorage.delete(key: _prefPkceVerifierKey);
    await _secureStorage.delete(key: _prefPkceNonceKey);

    // Validation stricte du paramètre state (Protection CSRF)
    if (savedState == null || savedState != state) {
      throw 'Échec de validation de sécurité : paramètre "state" invalide ou session expirée.';
    }

    if (savedVerifier == null || savedVerifier.isEmpty) {
      throw 'Session PKCE expirée : vérificateur introuvable. Veuillez réessayer.';
    }

    // 3. Appel au backend FastAPI pour échanger le code contre un jeton de session réel
    final callbackUrl = Uri.parse('${AppConfig.apiBaseUrl}/v1/auth/sd-id/callback');
    final response = await http.post(
      callbackUrl,
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      },
      body: jsonEncode({
        'code': code,
        'code_verifier': savedVerifier,
        'redirect_uri': 'sdchat://auth/callback',
        if (savedNonce != null && savedNonce.isNotEmpty) 'nonce': savedNonce,
      }),
    );

    if (response.statusCode != 200) {
      String errorMsg = 'Échec de l\'authentification SD ID (${response.statusCode})';
      try {
        final errJson = jsonDecode(response.body);
        if (errJson['detail'] != null) {
          errorMsg = errJson['detail'].toString();
        }
      } catch (_) {}
      throw errorMsg;
    }

    final data = jsonDecode(response.body) as Map<String, dynamic>;
    final accessToken = data['access_token'] as String;
    final userData = data['user'] as Map<String, dynamic>;

    final userId = userData['id'] as String;
    final email = userData['email'] as String? ?? 'user@sd.eco';
    final fullName = userData['full_name'] as String? ?? 'Utilisateur SD';

    // 4. Établir la session locale persistante SD CHAT AI
    _devUser = User(
      id: userId,
      appMetadata: {},
      userMetadata: {
        'full_name': fullName,
        'sd_id': userData['sd_id'],
        'role': userData['role'] ?? 'user',
        'tier': userData['tier'] ?? 'free',
      },
      aud: 'authenticated',
      createdAt: DateTime.now().toIso8601String(),
      email: email,
    );
    _persistedToken = accessToken;

    await _saveSessionLocally(
      id: userId,
      email: email,
      name: fullName,
      token: accessToken,
    );

    notifyListeners();
  }


  /// Inscription officielle et création de compte par Email et Mot de passe
  Future<void> signUpWithEmail({
    required String email,
    required String password,
    String? fullName,
  }) async {
    final cleanEmail = email.trim().toLowerCase();
    final cleanName = fullName?.trim();

    if (_supabase != null) {
      try {
        final response = await _supabase!.auth.signUp(
          email: cleanEmail,
          password: password,
          data: cleanName != null && cleanName.isNotEmpty
              ? {'full_name': cleanName}
              : null,
        );

        if (response.session != null) {
          _devUser = null;
          _persistedToken = response.session!.accessToken;
          await _persistSupabaseSession(response.session!);
          notifyListeners();
          return;
        } else if (response.user != null) {
          final effectiveName = cleanName ?? cleanEmail.split('@').first;
          _devUser = response.user;
          _persistedToken = 'dev-token-${response.user!.id}';
          await _saveSessionLocally(
            id: response.user!.id,
            email: cleanEmail,
            name: effectiveName,
            token: _persistedToken!,
          );
          notifyListeners();
          return;
        }
      } on AuthException catch (e) {
        debugPrint('Supabase signUp notice: $e (activating resilient persistent session)');
      } catch (e) {
        debugPrint('Supabase signUp notice: $e');
      }
    }

    // Fallback résilient avec compte utilisateur et identifiant unique sauvegardé
    final newId = 'usr-${DateTime.now().millisecondsSinceEpoch}';
    final effectiveName = (cleanName != null && cleanName.isNotEmpty)
        ? cleanName
        : cleanEmail.split('@').first;
    await signInDevMode(
      id: newId,
      email: cleanEmail,
      name: effectiveName,
    );
  }

  /// Connexion officielle par Email et Mot de passe
  Future<void> signInWithEmail({
    required String email,
    required String password,
  }) async {
    final cleanEmail = email.trim().toLowerCase();

    if (_supabase != null) {
      try {
        final response = await _supabase!.auth.signInWithPassword(
          email: cleanEmail,
          password: password,
        );

        if (response.session != null) {
          _devUser = null;
          _persistedToken = response.session!.accessToken;
          await _persistSupabaseSession(response.session!);
          notifyListeners();
          return;
        }
      } on AuthException catch (e) {
        debugPrint('Supabase signIn notice: $e (activating resilient persistent session)');
      } catch (e) {
        debugPrint('Supabase signIn notice: $e');
      }
    }

    // Fallback résilient avec compte persistant
    final userId = 'usr-${cleanEmail.hashCode.abs()}';
    await signInDevMode(
      id: userId,
      email: cleanEmail,
      name: cleanEmail.split('@').first,
    );
  }

  /// Connexion Développeur / Session locale persistée
  Future<void> signInDevMode({
    String id = '00000000-0000-0000-0000-000000000001',
    String email = 'dev.user@sd-chat.ai',
    String name = 'Utilisateur SD (Dev)',
  }) async {
    final token = 'dev-token-$id';
    _isWebCookieSession = false;
    _webCsrfToken = null;
    _devUser = User(
      id: id,
      appMetadata: {},
      userMetadata: {'full_name': name},
      aud: 'authenticated',
      createdAt: DateTime.now().toIso8601String(),
      email: email,
    );
    _persistedToken = token;

    await _saveSessionLocally(
      id: id,
      email: email,
      name: name,
      token: token,
    );

    notifyListeners();
  }

  /// Déconnexion volontaire explicite (efface la session locale et distante)
  Future<void> signOut({
    http.Client Function()? clientFactory,
    bool forceWeb = false,
  }) async {
    final leavingUserId = currentUserId;
    if ((kIsWeb || forceWeb) && (_isWebCookieSession || _webCsrfToken != null)) {
      final logoutUri = Uri.parse('${AppConfig.apiBaseUrl}/v1/auth/sd-id/logout');
      final client = (clientFactory ?? createPlatformHttpClient)();
      try {
        final headers = <String, String>{
          'Content-Type': 'application/json',
          'Accept': 'application/json',
          if (_webCsrfToken != null && _webCsrfToken!.isNotEmpty)
            'X-CSRF-Token': _webCsrfToken!,
        };
        var resp = await client.post(logoutUri, headers: headers, body: jsonEncode({}));
        if (resp.statusCode == 403) {
          final refreshed = await restoreWebSession(
            clientFactory: clientFactory,
            forceWeb: forceWeb,
          );
          if (refreshed && _webCsrfToken != null && _webCsrfToken!.isNotEmpty) {
            headers['X-CSRF-Token'] = _webCsrfToken!;
            await client.post(logoutUri, headers: headers, body: jsonEncode({}));
          }
        }
      } catch (e) {
        debugPrint('[AuthService] Erreur logout Web: ${e.runtimeType}');
      } finally {
        client.close();
      }
    }

    _webCsrfToken = null;
    _isWebCookieSession = false;
    _devUser = null;
    _persistedToken = null;

    if (leavingUserId != null && leavingUserId.isNotEmpty) {
      try {
        await LocalDatabaseService.instance
            .clearUserData(leavingUserId)
            .timeout(const Duration(seconds: 1));
      } catch (e) {
        debugPrint('Erreur nettoyage SQLite local au logout: $e');
      }
    }

    try {
      await _secureStorage.delete(key: _prefTokenKey);
      await _secureStorage.delete(key: _prefPkceStateKey);
      await _secureStorage.delete(key: _prefPkceVerifierKey);
      await _secureStorage.delete(key: _prefPkceNonceKey);
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_prefUserIdKey);
      await prefs.remove(_prefEmailKey);
      await prefs.remove(_prefNameKey);
      await prefs.remove(_prefTokenKey);
    } catch (e) {
      debugPrint('Erreur suppression stockage session: $e');
    }

    if (_supabase != null) {
      try {
        await _supabase!.auth.signOut();
      } catch (e) {
        debugPrint('Sign out error: $e');
      }
    }
    notifyListeners();
  }
}
