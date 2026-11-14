import 'dart:convert';
import 'dart:math';
import 'package:crypto/crypto.dart';

/// Utilitaire cryptographique pour PKCE (RFC 7636) dans SD CHAT AI
class SdChatPkceHelper {
  SdChatPkceHelper._();

  static const String _charset =
      'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~';

  /// Génère un code_verifier haute entropie (64 caractères aléatoires)
  static String generateCodeVerifier([int length = 64]) {
    final effectiveLength = length.clamp(43, 128);
    final random = Random.secure();
    return List.generate(
      effectiveLength,
      (_) => _charset[random.nextInt(_charset.length)],
    ).join();
  }

  /// Dérive le code_challenge S256 à partir du code_verifier
  static String deriveCodeChallenge(String verifier) {
    final bytes = utf8.encode(verifier);
    final digest = sha256.convert(bytes);
    return base64Url.encode(digest.bytes).replaceAll('=', '');
  }

  /// Génère un state aléatoire pour la protection CSRF
  static String generateState([int length = 32]) {
    final random = Random.secure();
    return List.generate(
      length,
      (_) => _charset[random.nextInt(_charset.length)],
    ).join();
  }
}
