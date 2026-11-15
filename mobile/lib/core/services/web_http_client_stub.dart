import 'package:http/http.dart' as http;

/// Crée un client HTTP natif (Android / Desktop / Tests).
http.Client createPlatformHttpClient() => http.Client();
