import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import '../config/app_config.dart';

class RemoteConfigService extends ChangeNotifier {
  static final RemoteConfigService _instance = RemoteConfigService._internal();
  static RemoteConfigService get instance => _instance;
  factory RemoteConfigService() => _instance;
  RemoteConfigService._internal();

  static const String _prefCacheKey = 'sd_chat_remote_config_cache';

  bool _isInitialized = false;
  bool _isLoading = false;

  // Valeurs par défaut sûres (mode hors-ligne ou initialisation)
  Map<String, dynamic> _config = {
    'maintenance_mode': {'enabled': false, 'message': ''},
    'registrations_open': true,
    'version_policy': {
      'min_version': '1.0.0',
      'recommended_version': '1.0.0',
      'force_update': false,
      'play_store_url': 'https://play.google.com/store/apps/details?id=com.sd.chat.sd_chat_ai',
      'release_notes': '',
    },
    'announcement': {'enabled': false, 'title': '', 'message': '', 'type': 'info'},
    'feature_flags': {
      'voice_dictation_enabled': true,
      'attachments_enabled': true,
      'web_search_enabled': false,
      'multimodal_vision_enabled': true,
      'export_conversations_enabled': true,
    },
    'default_model': 'gemini-3.8-flash',
    'available_models': [],
    'plans': [],
  };

  bool get isInitialized => _isInitialized;
  bool get isLoading => _isLoading;

  bool get isMaintenanceMode =>
      _config['maintenance_mode']?['enabled'] == true;

  String get maintenanceMessage =>
      _config['maintenance_mode']?['message'] as String? ??
      'SD CHAT AI est en maintenance temporaire. Veuillez réessayer ultérieurement.';

  bool get registrationsOpen =>
      _config['registrations_open'] != false;

  String get minAppVersion =>
      _config['version_policy']?['min_version'] as String? ?? '1.0.0';

  String get recommendedAppVersion =>
      _config['version_policy']?['recommended_version'] as String? ?? '1.0.0';

  bool get isForceUpdate =>
      _config['version_policy']?['force_update'] == true;

  String get playStoreUrl =>
      _config['version_policy']?['play_store_url'] as String? ??
      'https://play.google.com/store/apps/details?id=com.sd.chat.sd_chat_ai';

  String get releaseNotes =>
      _config['version_policy']?['release_notes'] as String? ?? '';

  bool get hasAnnouncement =>
      _config['announcement']?['enabled'] == true &&
      (_config['announcement']?['message'] as String? ?? '').isNotEmpty;

  Map<String, dynamic>? get announcement =>
      _config['announcement'] as Map<String, dynamic>?;

  String get defaultModel =>
      _config['default_model'] as String? ?? 'gemini-3.8-flash';

  List<dynamic> get availableModels =>
      (_config['available_models'] as List<dynamic>?) ?? [];

  List<dynamic> get publicPlans =>
      (_config['plans'] as List<dynamic>?) ?? [];

  bool isFeatureEnabled(String flagKey, {bool defaultValue = true}) {
    final flags = _config['feature_flags'];
    if (flags is Map && flags.containsKey(flagKey)) {
      return flags[flagKey] == true;
    }
    return defaultValue;
  }

  /// Initialise la configuration au démarrage : charge le cache local puis actualise en tâche de fond.
  Future<void> initialize() async {
    if (_isInitialized) return;

    try {
      final prefs = await SharedPreferences.getInstance();
      final cachedJson = prefs.getString(_prefCacheKey);
      if (cachedJson != null && cachedJson.isNotEmpty) {
        final decoded = jsonDecode(cachedJson) as Map<String, dynamic>;
        _config = {..._config, ...decoded};
      }
    } catch (e) {
      debugPrint('[RemoteConfig] Erreur lecture cache local: $e');
    }

    _isInitialized = true;
    notifyListeners();

    // Actualisation réseau asynchrone non-bloquante
    fetchRemoteConfig();
  }

  /// Récupère la dernière configuration distante depuis le backend FastAPI.
  Future<bool> fetchRemoteConfig() async {
    _isLoading = true;
    try {
      final uri = Uri.parse('${AppConfig.apiBaseUrl}/v1/app/config');
      final resp = await http.get(uri, headers: {
        'Accept': 'application/json',
      }).timeout(const Duration(seconds: 8));

      if (resp.statusCode == 200) {
        final data = jsonDecode(utf8.decode(resp.bodyBytes)) as Map<String, dynamic>;
        _config = {..._config, ...data};

        // Mise en cache local pour résilience hors-ligne
        try {
          final prefs = await SharedPreferences.getInstance();
          await prefs.setString(_prefCacheKey, jsonEncode(_config));
        } catch (_) {}

        notifyListeners();
        return true;
      }
    } catch (e) {
      debugPrint('[RemoteConfig] Notice actualisation réseau (utilisation du cache local): $e');
    } finally {
      _isLoading = false;
    }
    return false;
  }
}
