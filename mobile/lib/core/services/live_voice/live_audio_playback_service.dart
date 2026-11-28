import 'dart:async';
import 'dart:collection';
import 'dart:typed_data';

import 'package:flutter_pcm_sound/flutter_pcm_sound.dart';

/// Current state of progressive PCM playback for Live Voice.
enum LivePlaybackStatus {
  idle,
  playing,
  stopped,
  error,
}

/// Abstraction over the native PCM sound player so unit tests can mock playback.
abstract class LivePcmPlayerAdapter {
  Future<void> setup({
    required int sampleRate,
    required int channelCount,
  });

  Future<void> setFeedThreshold(int frames);

  void setFeedCallback(void Function(int remainingFrames)? callback);

  Future<void> feed(List<int> samples);

  Future<void> play();

  Future<void> release();
}

/// Production [LivePcmPlayerAdapter] backed by `package:flutter_pcm_sound`.
class FlutterPcmSoundAdapter implements LivePcmPlayerAdapter {
  @override
  Future<void> setup({
    required int sampleRate,
    required int channelCount,
  }) {
    return FlutterPcmSound.setup(
      sampleRate: sampleRate,
      channelCount: channelCount,
    );
  }

  @override
  Future<void> setFeedThreshold(int frames) {
    return FlutterPcmSound.setFeedThreshold(frames);
  }

  @override
  void setFeedCallback(void Function(int remainingFrames)? callback) {
    FlutterPcmSound.setFeedCallback(callback);
  }

  @override
  Future<void> feed(List<int> samples) {
    return FlutterPcmSound.feed(PcmArrayInt16.fromList(samples));
  }

  @override
  Future<void> play() async {
    FlutterPcmSound.start();
  }

  @override
  Future<void> release() {
    return FlutterPcmSound.release();
  }
}

/// Streams raw 16-bit signed mono 24 kHz little-endian PCM chunks progressively.
///
/// Uses a bounded in-memory queue and supports immediate buffer clearing on
/// barge-in / interruption.
class LiveAudioPlaybackService {
  LiveAudioPlaybackService({
    LivePcmPlayerAdapter? player,
    this.maxQueuedChunks = 48,
    this.onPlaybackChanged,
  }) : _player = player ?? FlutterPcmSoundAdapter();

  static const int sampleRate = 24000;
  static const int channels = 1;
  static const int bitsPerSample = 16;
  static const String mimeType = 'audio/pcm;rate=24000';
  static const int feedThresholdFrames = 2400;

  final LivePcmPlayerAdapter _player;
  final int maxQueuedChunks;
  final void Function(LivePlaybackStatus status)? onPlaybackChanged;

  final Queue<List<int>> _sampleQueue = Queue<List<int>>();

  LivePlaybackStatus _status = LivePlaybackStatus.idle;
  String? _lastError;
  bool _initialized = false;
  bool _feeding = false;
  bool _disposed = false;
  int _generation = 0;
  int? _carryByte;

  LivePlaybackStatus get status => _status;
  int get queuedChunkCount => _sampleQueue.length;
  bool get isPlaying => _status == LivePlaybackStatus.playing;
  String? get lastError => _lastError;

  Future<bool> initialize() async {
    if (_disposed) return false;
    if (_initialized) return true;

    try {
      await _player.setup(sampleRate: sampleRate, channelCount: channels);
      await _player.setFeedThreshold(feedThresholdFrames);
      _player.setFeedCallback(_onFeedRequested);
      _initialized = true;
      _lastError = null;
      return true;
    } catch (error) {
      _lastError = 'Failed to initialize audio playback: $error';
      _setStatus(LivePlaybackStatus.error);
      return false;
    }
  }

  /// Enqueues a 16-bit little-endian PCM chunk and starts streaming playback.
  Future<void> enqueueChunk(Uint8List pcmBytes) async {
    if (_disposed || pcmBytes.isEmpty) return;

    if (!_initialized) {
      final ok = await initialize();
      if (!ok) return;
    }

    final samples = _decodePcm16LittleEndian(pcmBytes);
    if (samples.isEmpty) return;

    // Backpressure: bound queue length by dropping the oldest buffered chunk.
    while (_sampleQueue.length >= maxQueuedChunks) {
      _sampleQueue.removeFirst();
    }
    _sampleQueue.addLast(samples);

    if (_status != LivePlaybackStatus.playing) {
      _setStatus(LivePlaybackStatus.playing);
      try {
        await _player.play();
      } catch (error) {
        _lastError = 'Audio playback error: $error';
        _setStatus(LivePlaybackStatus.error);
        return;
      }
    }

    await _drainQueue();
  }

  /// Immediately clears pending audio buffers and halts active playback.
  Future<void> stopAndClear() async {
    _generation++;
    _sampleQueue.clear();
    _carryByte = null;
    _feeding = false;

    if (_initialized) {
      _initialized = false;
      _player.setFeedCallback(null);
      try {
        await _player.release();
      } catch (_) {
        // Ignore release errors during interruption/teardown.
      }
    }

    if (!_disposed) {
      _setStatus(LivePlaybackStatus.stopped);
    }
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    await stopAndClear();
  }

  void _onFeedRequested(int remainingFrames) {
    if (_disposed || _status != LivePlaybackStatus.playing) return;
    if (_sampleQueue.isEmpty) {
      if (remainingFrames <= 0) {
        _setStatus(LivePlaybackStatus.idle);
      }
      return;
    }
    unawaited(_drainQueue());
  }

  Future<void> _drainQueue() async {
    if (_feeding || _disposed || !_initialized) return;
    _feeding = true;
    final epoch = _generation;

    try {
      while (!_disposed &&
          _initialized &&
          epoch == _generation &&
          _sampleQueue.isNotEmpty) {
        final nextSamples = _sampleQueue.removeFirst();
        await _player.feed(nextSamples);
      }
    } catch (error) {
      if (epoch == _generation && !_disposed) {
        _lastError = 'Failed while feeding PCM audio: $error';
        _setStatus(LivePlaybackStatus.error);
      }
    } finally {
      _feeding = false;
    }
  }

  List<int> _decodePcm16LittleEndian(Uint8List rawBytes) {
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

    if (aligned.length < 2) return const <int>[];

    final byteData = ByteData.sublistView(aligned);
    final sampleCount = aligned.length ~/ 2;
    return List<int>.generate(
      sampleCount,
      (index) => byteData.getInt16(index * 2, Endian.little),
      growable: false,
    );
  }

  void _setStatus(LivePlaybackStatus next) {
    if (_status == next) return;
    _status = next;
    onPlaybackChanged?.call(next);
  }
}
