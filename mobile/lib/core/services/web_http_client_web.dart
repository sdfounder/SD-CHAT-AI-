import 'package:http/browser_client.dart';
import 'package:http/http.dart' as http;

/// Crée un client HTTP Web avec credentials: include (cookies HttpOnly + CSRF).
http.Client createPlatformHttpClient() => BrowserClient()..withCredentials = true;
