import 'package:flutter_test/flutter_test.dart';
import 'package:sd_chat_ai/core/security/pkce_helper.dart';

void main() {
  group('SD CHAT AI — Cryptographie PKCE (RFC 7636)', () {
    test('Génération de code_verifier haute entropie (43 à 128 caractères)', () {
      final verifier = SdChatPkceHelper.generateCodeVerifier(64);

      expect(verifier.length, equals(64));
      // Vérifier que tous les caractères appartiennent à l'alphabet RFC 7636 [A-Z, a-z, 0-9, -._~]
      final rfc7636Regex = RegExp(r'^[A-Za-z0-9\-\._~]+$');
      expect(rfc7636Regex.hasMatch(verifier), isTrue);
    });

    test('Dérivation de code_challenge S256 (SHA-256 base64url sans padding)', () {
      // Vecteur de test RFC 7636 officiel (Section 4.1 & 4.2)
      // verifier = 'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'
      // challenge S256 attendu = 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM'
      const testVerifier = 'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk';
      final challenge = SdChatPkceHelper.deriveCodeChallenge(testVerifier);

      expect(challenge, equals('E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM'));
      expect(challenge.contains('='), isFalse); // Sans padding '='
      expect(challenge.contains('+'), isFalse); // Base64URL sans '+'
      expect(challenge.contains('/'), isFalse); // Base64URL sans '/'
    });

    test('Génération de state aléatoire pour protection CSRF', () {
      final state1 = SdChatPkceHelper.generateState(32);
      final state2 = SdChatPkceHelper.generateState(32);

      expect(state1.length, equals(32));
      expect(state2.length, equals(32));
      expect(state1, isNot(equals(state2))); // Doit être imprévisible
    });
  });
}
