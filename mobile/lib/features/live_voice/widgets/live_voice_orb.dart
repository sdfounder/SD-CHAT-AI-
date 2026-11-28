import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../../core/services/live_voice/live_voice_models.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';

/// Lightweight, GPU-friendly animated AI orb reflecting [LiveVoiceService] state.
///
/// Uses a single [AnimationController] and a [CustomPainter] wrapped in a
/// [RepaintBoundary] so 60 Hz mobile devices (e.g. TECNO POP 9) stay smooth
/// without shaders or heavy 3D layers.
class LiveVoiceOrb extends StatefulWidget {
  const LiveVoiceOrb({
    super.key,
    required this.state,
    this.isMuted = false,
    this.isSpeakingAudio = false,
    this.size = 180,
  });

  final LiveVoiceState state;
  final bool isMuted;
  final bool isSpeakingAudio;
  final double size;

  @override
  State<LiveVoiceOrb> createState() => _LiveVoiceOrbState();
}

class _LiveVoiceOrbState extends State<LiveVoiceOrb>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 2200),
    );
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _syncAnimation();
  }

  @override
  void didUpdateWidget(covariant LiveVoiceOrb oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.state != widget.state ||
        oldWidget.isMuted != widget.isMuted ||
        oldWidget.isSpeakingAudio != widget.isSpeakingAudio) {
      _syncAnimation();
    }
  }

  void _syncAnimation() {
    final reduceMotion = context.sdReduceMotion;
    if (reduceMotion ||
        widget.state == LiveVoiceState.ended ||
        widget.state == LiveVoiceState.error) {
      _controller.stop();
      _controller.value = 0.0;
      return;
    }

    final targetDuration = switch (widget.state) {
      LiveVoiceState.speaking => const Duration(milliseconds: 1100),
      LiveVoiceState.thinking ||
      LiveVoiceState.connecting ||
      LiveVoiceState.reconnecting =>
        const Duration(milliseconds: 1400),
      LiveVoiceState.listening => const Duration(milliseconds: 1800),
      _ => const Duration(milliseconds: 2600),
    };

    if (_controller.duration != targetDuration) {
      _controller.duration = targetDuration;
    }
    if (!_controller.isAnimating) {
      _controller.repeat();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;

    final Color coreColor;
    if (widget.state == LiveVoiceState.error) {
      coreColor = colors.error;
    } else if (widget.isMuted) {
      coreColor = colors.textMuted;
    } else if (widget.state == LiveVoiceState.speaking || widget.isSpeakingAudio) {
      coreColor = colors.accent;
    } else if (widget.state == LiveVoiceState.thinking) {
      coreColor = colors.warning;
    } else if (widget.state == LiveVoiceState.listening ||
        widget.state == LiveVoiceState.ready) {
      coreColor = colors.accent;
    } else {
      coreColor = colors.textSecondary;
    }

    return Semantics(
      label: 'Noyau IA Live Voice',
      child: RepaintBoundary(
        child: SizedBox(
          width: widget.size,
          height: widget.size,
          child: AnimatedBuilder(
            animation: _controller,
            builder: (context, _) {
              final t = reduceMotion ? 0.0 : _controller.value;
              return CustomPaint(
                painter: _LiveVoiceOrbPainter(
                  progress: t,
                  state: widget.state,
                  isMuted: widget.isMuted,
                  coreColor: coreColor,
                  surfaceColor: colors.surface,
                  reduceMotion: reduceMotion,
                ),
                child: Center(
                  child: _buildCenterGlyph(colors, coreColor),
                ),
              );
            },
          ),
        ),
      ),
    );
  }

  Widget _buildCenterGlyph(SDChatPaletteExtension colors, Color coreColor) {
    final IconData icon;
    if (widget.state == LiveVoiceState.error) {
      icon = Icons.error_outline_rounded;
    } else if (widget.isMuted) {
      icon = Icons.mic_off_rounded;
    } else if (widget.state == LiveVoiceState.speaking) {
      icon = Icons.graphic_eq_rounded;
    } else if (widget.state == LiveVoiceState.thinking) {
      icon = Icons.auto_awesome_rounded;
    } else if (widget.state == LiveVoiceState.connecting ||
        widget.state == LiveVoiceState.reconnecting) {
      icon = Icons.sync_rounded;
    } else if (widget.state == LiveVoiceState.ended) {
      icon = Icons.check_rounded;
    } else {
      icon = Icons.mic_rounded;
    }

    return Icon(
      icon,
      size: widget.size * 0.21,
      color: widget.state == LiveVoiceState.error || widget.isMuted
          ? Colors.white
          : colors.onAccent,
    );
  }
}

class _LiveVoiceOrbPainter extends CustomPainter {
  _LiveVoiceOrbPainter({
    required this.progress,
    required this.state,
    required this.isMuted,
    required this.coreColor,
    required this.surfaceColor,
    required this.reduceMotion,
  });

  final double progress;
  final LiveVoiceState state;
  final bool isMuted;
  final Color coreColor;
  final Color surfaceColor;
  final bool reduceMotion;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height / 2);
    final maxRadius = size.width / 2;
    final sine = math.sin(progress * 2 * math.pi);

    // Subtle outer ambient halo.
    final haloAlpha = switch (state) {
      LiveVoiceState.speaking => 0.24 + 0.08 * sine,
      LiveVoiceState.listening => 0.16 + 0.06 * sine,
      LiveVoiceState.thinking => 0.18 + 0.06 * sine,
      LiveVoiceState.error => 0.18,
      _ => 0.10 + 0.03 * sine,
    };

    final haloPaint = Paint()
      ..shader = RadialGradient(
        colors: <Color>[
          coreColor.withValues(alpha: haloAlpha.clamp(0.05, 0.36)),
          coreColor.withValues(alpha: 0.0),
        ],
      ).createShader(Rect.fromCircle(center: center, radius: maxRadius));
    canvas.drawCircle(center, maxRadius, haloPaint);

    // Expanding vocal wave rings during listening / speaking.
    if (!reduceMotion &&
        !isMuted &&
        (state == LiveVoiceState.listening || state == LiveVoiceState.speaking)) {
      final waveCount = state == LiveVoiceState.speaking ? 2 : 1;
      for (var i = 0; i < waveCount; i++) {
        final phase = (progress + i / waveCount) % 1.0;
        final waveRadius = maxRadius * (0.42 + phase * 0.50);
        final waveOpacity = (1.0 - phase) * (state == LiveVoiceState.speaking ? 0.42 : 0.26);
        final wavePaint = Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = state == LiveVoiceState.speaking ? 2.2 : 1.5
          ..color = coreColor.withValues(alpha: waveOpacity.clamp(0.0, 0.5));
        canvas.drawCircle(center, waveRadius, wavePaint);
      }
    }

    // Rotating arc during connecting / reconnecting / thinking.
    if (!reduceMotion &&
        (state == LiveVoiceState.connecting ||
            state == LiveVoiceState.reconnecting ||
            state == LiveVoiceState.thinking)) {
      final arcPaint = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.6
        ..strokeCap = StrokeCap.round
        ..color = coreColor.withValues(alpha: 0.78);
      final arcRadius = maxRadius * 0.52;
      final startAngle = progress * 2 * math.pi;
      canvas.drawArc(
        Rect.fromCircle(center: center, radius: arcRadius),
        startAngle,
        math.pi * 0.75,
        false,
        arcPaint,
      );
    }

    // Core sphere with gentle state-driven breathing.
    final scaleFactor = reduceMotion
        ? 1.0
        : switch (state) {
            LiveVoiceState.speaking => 1.0 + 0.08 * sine,
            LiveVoiceState.listening => 1.0 + 0.045 * sine,
            LiveVoiceState.thinking => 0.96 + 0.04 * sine,
            _ => 0.98 + 0.02 * sine,
          };
    final coreRadius = maxRadius * 0.36 * scaleFactor;

    final corePaint = Paint()
      ..shader = RadialGradient(
        center: const Alignment(-0.25, -0.25),
        colors: <Color>[
          Color.lerp(coreColor, Colors.white, 0.22) ?? coreColor,
          coreColor,
          Color.lerp(coreColor, surfaceColor, 0.20) ?? coreColor,
        ],
      ).createShader(Rect.fromCircle(center: center, radius: coreRadius));

    canvas.drawCircle(center, coreRadius, corePaint);
  }

  @override
  bool shouldRepaint(covariant _LiveVoiceOrbPainter oldDelegate) {
    return oldDelegate.progress != progress ||
        oldDelegate.state != state ||
        oldDelegate.isMuted != isMuted ||
        oldDelegate.coreColor != coreColor ||
        oldDelegate.reduceMotion != reduceMotion;
  }
}
