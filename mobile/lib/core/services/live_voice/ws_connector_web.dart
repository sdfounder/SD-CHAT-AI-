import 'package:web_socket_channel/web_socket_channel.dart';

WebSocketChannel connectLiveVoiceWebSocket(
  Uri uri, {
  Map<String, String>? headers,
}) {
  // Les navigateurs n'autorisent pas d'en-têtes HTTP personnalisés sur WebSocket ;
  // l'authentification Web s'appuie sur le cookie HttpOnly same-origin SD ID.
  return WebSocketChannel.connect(uri);
}
