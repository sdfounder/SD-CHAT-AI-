import 'dart:convert';
import 'dart:typed_data';

enum LiveVoiceState {
  idle,
  connecting,
  ready,
  listening,
  thinking,
  speaking,
  reconnecting,
  error,
  ended,
}

enum LiveVoiceClientEventType {
  start('start'),
  config('config'),
  audioChunk('audio_chunk'),
  audio('audio'),
  mute('mute'),
  unmute('unmute'),
  interrupt('interrupt'),
  ping('ping'),
  endSession('end_session');

  const LiveVoiceClientEventType(this.wireName);
  final String wireName;
}

enum LiveVoiceServerEventType {
  sessionReady('session_ready'),
  status('status'),
  listening('listening'),
  thinking('thinking'),
  speaking('speaking'),
  transcript('transcript'),
  transcriptPartial('transcript_partial'),
  transcriptFinal('transcript_final'),
  assistantTranscript('assistant_transcript'),
  audio('audio'),
  audioChunk('audio_chunk'),
  interrupted('interrupted'),
  quota('quota'),
  pong('pong'),
  error('error'),
  sessionEnd('session_end'),
  unknown('unknown');

  const LiveVoiceServerEventType(this.wireName);
  final String wireName;

  static LiveVoiceServerEventType fromWire(String? raw) {
    if (raw == null) return LiveVoiceServerEventType.unknown;
    for (final val in values) {
      if (val.wireName == raw) return val;
    }
    return LiveVoiceServerEventType.unknown;
  }
}

class LiveVoiceQuota {
  final String plan;
  final int dailyLimitSeconds;
  final int usedSeconds;
  final int remainingSeconds;
  final int maxSessionSeconds;
  final bool isPersistent;

  const LiveVoiceQuota({
    required this.plan,
    required this.dailyLimitSeconds,
    required this.usedSeconds,
    required this.remainingSeconds,
    required this.maxSessionSeconds,
    this.isPersistent = false,
  });

  factory LiveVoiceQuota.fromJson(Map<String, dynamic> json) {
    return LiveVoiceQuota(
      plan: (json['plan'] as String?) ?? 'free',
      dailyLimitSeconds: (json['daily_limit_seconds'] as num?)?.toInt() ?? 0,
      usedSeconds: (json['used_seconds'] as num?)?.toInt() ?? 0,
      remainingSeconds: (json['remaining_seconds'] as num?)?.toInt() ?? 0,
      maxSessionSeconds: (json['max_session_seconds'] as num?)?.toInt() ?? 0,
      isPersistent: (json['is_persistent'] as bool?) ?? false,
    );
  }
}

class LiveVoiceTranscript {
  final String role;
  final String text;
  final bool isFinal;
  final DateTime timestamp;

  const LiveVoiceTranscript({
    required this.role,
    required this.text,
    required this.isFinal,
    required this.timestamp,
  });
}

class LiveVoiceServerEvent {
  final LiveVoiceServerEventType type;
  final String? sessionId;
  final Map<String, dynamic> payload;

  const LiveVoiceServerEvent({
    required this.type,
    this.sessionId,
    this.payload = const {},
  });

  static LiveVoiceServerEvent? tryParse(dynamic rawMessage) {
    try {
      if (rawMessage is! String || rawMessage.trim().isEmpty) return null;
      final decoded = jsonDecode(rawMessage);
      if (decoded is! Map<String, dynamic>) return null;
      final type = LiveVoiceServerEventType.fromWire(decoded['type'] as String?);
      final rawPayload = decoded['payload'];
      final payload = rawPayload is Map<String, dynamic>
          ? rawPayload
          : <String, dynamic>{};
      return LiveVoiceServerEvent(
        type: type,
        sessionId: decoded['session_id'] as String?,
        payload: payload,
      );
    } catch (_) {
      return null;
    }
  }

  Uint8List? decodeAudioBytes() {
    final b64 = payload['data'];
    if (b64 is! String || b64.isEmpty) return null;
    try {
      return base64Decode(b64);
    } catch (_) {
      return null;
    }
  }
}
