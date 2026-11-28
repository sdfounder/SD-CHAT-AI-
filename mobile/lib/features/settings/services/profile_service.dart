import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:image_picker/image_picker.dart';
import '../../../core/config/app_config.dart';
import '../../../core/services/auth_service.dart';
import '../../../core/services/sd_api_http_client.dart';

class ProfileService {
  static final ProfileService instance = ProfileService._internal();
  factory ProfileService() => instance;
  ProfileService._internal();

  static const Duration requestTimeout = Duration(seconds: 10);

  final ImagePicker _picker = ImagePicker();
  final SdApiHttpClient _apiClient = SdApiHttpClient();

  String? _lastError;
  String? get lastError => _lastError;

  bool _hasActiveSession() {
    final auth = AuthService();
    final token = auth.accessToken;
    return auth.isWebCookieSession || (token != null && token.isNotEmpty);
  }

  Future<Map<String, dynamic>?> fetchProfile({
    SdApiHttpClient? apiClient,
    bool? hasActiveSessionOverride,
  }) async {
    _lastError = null;
    final hasSession = hasActiveSessionOverride ?? _hasActiveSession();
    if (!hasSession) {
      _lastError = 'Session utilisateur inactive.';
      return null;
    }

    try {
      final client = apiClient ?? _apiClient;
      final response = await client.get(
        Uri.parse('${AppConfig.apiBaseUrl}/v1/profile'),
        timeout: requestTimeout,
      );

      if (response.statusCode == 200) {
        return jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
      } else {
        debugPrint('Fetch profile failed: ${response.statusCode} - ${response.body}');
        _lastError = 'Impossible de charger le profil (HTTP ${response.statusCode}).';
        return null;
      }
    } on TimeoutException {
      debugPrint('Error fetchProfile: timeout');
      _lastError = 'Délai d\'attente dépassé lors du chargement du profil.';
      return null;
    } catch (e) {
      debugPrint('Error fetchProfile: $e');
      _lastError = 'Erreur réseau lors du chargement du profil.';
      return null;
    }
  }

  Future<bool> updateProfile({String? fullName, Map<String, dynamic>? preferences}) async {
    if (!_hasActiveSession()) return false;

    try {
      final body = <String, dynamic>{};
      if (fullName != null) body['full_name'] = fullName;
      if (preferences != null) body['preferences'] = preferences;

      final response = await _apiClient.patch(
        Uri.parse('${AppConfig.apiBaseUrl}/v1/profile'),
        body: jsonEncode(body),
      );

      return response.statusCode == 200;
    } catch (e) {
      debugPrint('Error updateProfile: $e');
      return false;
    }
  }

  Future<XFile?> pickImage(ImageSource source) async {
    try {
      final picked = await _picker.pickImage(
        source: source,
        maxWidth: 1024,
        maxHeight: 1024,
        imageQuality: 85,
      );
      return picked;
    } catch (e) {
      debugPrint('Error pickImage: $e');
      return null;
    }
  }

  Future<String?> uploadAvatar(XFile file) async {
    if (!_hasActiveSession()) return null;

    try {
      final uri = Uri.parse('${AppConfig.apiBaseUrl}/v1/profile/avatar');
      final bytes = await file.readAsBytes();
      final streamedResponse = await _apiClient.sendStreamed(() {
        final request = http.MultipartRequest('POST', uri);
        request.files.add(http.MultipartFile.fromBytes(
          'file',
          bytes,
          filename: file.name.isNotEmpty ? file.name : 'avatar.jpg',
        ));
        return request;
      });
      final response = await http.Response.fromStream(streamedResponse);

      if (response.statusCode == 200) {
        final data = jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;
        final newUrl = data['avatar_url'] as String?;
        return newUrl;
      } else {
        debugPrint('Upload avatar failed: ${response.statusCode} - ${response.body}');
        return null;
      }
    } catch (e) {
      debugPrint('Error uploadAvatar: $e');
      return null;
    }
  }
}
