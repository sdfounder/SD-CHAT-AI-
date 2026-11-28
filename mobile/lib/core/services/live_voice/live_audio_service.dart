import 'dart:async';
import 'dart:typed_data';

import 'package:record/record.dart';

/// Current state of microphone PCM capture for Live Voice.
enum LiveAudioStatus {
  idle,
  capturing,
  muted,
  permissionDenied,
  unavailable,
  error,
}

/// Abstraction over the platform audio recorder so unit tests can mock capture.
abstract class LiveAudioRecorderAdapter {
  Future<bool> hasPermission();

  Future<Stream<Uint8List>> startStream({
    required int sampleRate,
    required int numChannels,
  });

  Future<void> stop();

  Future<void> dispose();
}

/// Production [LiveAudioRecorderAdapter] backed by `package:record`.
class RecordAudioRecorderAdapter implements LiveAudioRecorderAdapter {
  RecordAudioRecorderAdapter({AudioRecorder? recorder})
      : _recorder = recorder ?? AudioRecorder();

  final AudioRecorder _recorder;

  @override
  Future<bool> hasPermission() => _recorder.hasPermission();

  @override
  Future<Stream<Uint8List>> startStream({
    required int sampleRate,
    required int numChannels,
  }) {
    return _recorder.startStream(
      RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: sampleRate,
        numChannels: numChannels,
        echoCancel: true,
        noiseSuppress: true,
        autoGain: true,
      ),
    );
  }

  @override
  Future<void> stop() async {
    await _recorder.stop();
  }

  @override
  Future<void> dispose() => _recorder.dispose();
}

/// Captures raw 16-bit signed mono 16 kHz little-endian PCM chunks in memory.
///
/// Audio is streamed directly to listeners without ever being written to disk.
class LiveAudioService {
  LiveAudioService({
    LiveAudioRecorderAdapter? recorder,
    this.onStatusChanged,
  }) : _recorder = recorder ?? RecordAudioRecorderAdapter();

  static const int sampleRate = 16000;
  static const int channels = 1;
  static const int bitsPerSample = 16;
  static const String mimeType = 'audio/pcm;rate=16000';
  static const int maxChunkBytes = 65536;

  final LiveAudioRecorderAdapter _recorder;
  final void Function(LiveAudioStatus status)? onStatusChanged;

  final StreamController<Uint8List> _chunkController =
      StreamController<Uint8List>.broadcast();

  StreamSubscription<Uint8List>? _micSubscription;
  LiveAudioStatus _status = LiveAudioStatus.idle;
  String? _lastError;
  int? _carryByte;
  bool _disposed = false;

  Stream<Uint8List> get audioChunks => _chunkController.stream;
  LiveAudioStatus get status => _status;
  bool get isCapturing =>
      _status == LiveAudioStatus.capturing || _status == LiveAudioStatus.muted;
  bool get isMuted => _status == LiveAudioStatus.muted;
  String? get lastError => _lastError;

  /// Validates that [bytes] is non-empty and aligned to 16-bit PCM frames.
  static bool isValidPcm16Frame(Uint8List bytes) {
    return bytes.isNotEmpty && bytes.length.isEven && bytes.length <= maxChunkBytes;
  }

  Future<bool> startCapture() async {
    if (_disposed) return false;
    if (isCapturing) return true;

    _lastError = null;
    _carryByte = null;

    try {
      final granted = await _recorder.hasPermission();
      if (!granted) {
        _lastError = 'Microphone permission denied.';
        _setStatus(LiveAudioStatus.permissionDenied);
        return false;
      }

      final stream = await _recorder.startStream(
        sampleRate: sampleRate,
        numChannels: channels,
      );

      _micSubscription = stream.listen(
        _handleMicBytes,
        onError: (Object error) {
          _lastError = 'Microphone stream error: $error';
          _setStatus(LiveAudioStatus.error);
          unawaited(stopCapture(preserveErrorStatus: true));
        },
        onDone: () {
          if (isCapturing) {
            _setStatus(LiveAudioStatus.idle);
          }
        },
        cancelOnError: false,
      );

      _setStatus(LiveAudioStatus.capturing);
      return true;
    } catch (error) {
      final message = error.toString().toLowerCase();
      if (message.contains('permission')) {
        _lastError = 'Microphone permission denied.';
        _setStatus(LiveAudioStatus.permissionDenied);
      } else if (message.contains('unavailable') ||
          message.contains('no audio') ||
          message.contains('busy') ||
          message.contains('device')) {
        _lastError = 'Microphone is unavailable.';
        _setStatus(LiveAudioStatus.unavailable);
      } else {
        _lastError = 'Failed to start microphone capture: $error';
        _setStatus(LiveAudioStatus.error);
      }
      return false;
    }
  }

  void setMuted(bool muted) {
    if (!isCapturing) return;
    _carryByte = null;
    _setStatus(muted ? LiveAudioStatus.muted : LiveAudioStatus.capturing);
  }

  Future<void> stopCapture({bool preserveErrorStatus = false}) async {
    _carryByte = null;

    final sub = _micSubscription;
    _micSubscription = null;
    if (sub != null) {
      await sub.cancel();
    }

    try {
      await _recorder.stop();
    } catch (_) {
      // Ignore stop errors when recorder was already stopped or failed to start.
    }

    if (!preserveErrorStatus && !_disposed) {
      _setStatus(LiveAudioStatus.idle);
    }
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    await stopCapture(preserveErrorStatus: true);
    try {
      await _recorder.dispose();
    } catch (_) {
      // Ignore dispose errors on teardown.
    }
    await _chunkController.close();
  }

  void _handleMicBytes(Uint8List rawBytes) {
    if (_disposed || _status != LiveAudioStatus.capturing || rawBytes.isEmpty) {
      return;
    }

    Uint8List aligned = rawBytes;
    if (_carryByte != null) {
      final combined = Uint8List(rawBytes.length + 1);
      combined[0] = _carryByte!;
      combined.setRange(1, combined.length, rawBytes);
      _carryByte = null;
      aligned = combined;
    }

    if (aligned.length.isOdd) {
      _carryByte = aligned[aligned.length - 1];
      aligned = Uint8List.sublistView(aligned, 0, aligned.length - 1);
    }

    if (aligned.isEmpty) return;

    // Split oversized buffers into even-sized chunks within backend limits.
    var offset = 0;
    while (offset < aligned.length) {
      var end = offset + maxChunkBytes;
      if (end > aligned.length) {
        end = aligned.length;
      }
      final slice = Uint8List.fromList(aligned.sublist(offset, end));
      if (!_chunkController.isClosed) {
        _chunkController.add(slice);
      }
      offset = end;
    }
  }

  void _setStatus(LiveAudioStatus next) {
    if (_status == next) return;
    _status = next;
    onStatusChanged?.call(next);
  }
}
