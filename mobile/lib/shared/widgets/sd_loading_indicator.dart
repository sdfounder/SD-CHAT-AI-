import 'dart:math' as math;
import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import '../../core/theme/sd_chat_colors.dart';

/// Les quatre modes officiels du SD Loading System pour SD CHAT AI
enum SdLoadingMode {
  /// Anneau rouge & blanc avec logo SD officiel au centre et message optionnel
  major,

  /// Anneau compact rouge & blanc sans logo pour petites actions et boutons
  mini,

  /// Identité adaptée avec contraste renforcé pour interfaces claires
  light,

  /// Confirmation discrète après réussite réelle (ou état d'erreur cohérent)
  success,

  /// État d'alerte ou échec explicite
  error,
}

/// Indicateur de chargement officiel universel de l'écosystème SD
/// Design signature : Anneau rotatif bicolore Rouge SD (#FF2E55) & Blanc pur
class SdLoadingIndicator extends StatefulWidget {
  final SdLoadingMode mode;
  final double? size;
  final double? strokeWidth;
  final String? message;
  final Widget? centerLogo;
  final Color? primaryColor;
  final Color? secondaryColor;

  const SdLoadingIndicator({
    super.key,
    this.mode = SdLoadingMode.mini,
    this.size,
    this.strokeWidth,
    this.message,
    this.centerLogo,
    this.primaryColor,
    this.secondaryColor,
  });

  /// Constructeur usine pour un chargement majeur avec logo SD officiel
  const factory SdLoadingIndicator.major({
    Key? key,
    double? size,
    double? strokeWidth,
    String? message,
    Widget? centerLogo,
    Color? primaryColor,
    Color? secondaryColor,
  }) = _SdLoadingIndicatorMajor;

  /// Constructeur usine pour un mini indicateur compact sans logo
  const factory SdLoadingIndicator.mini({
    Key? key,
    double? size,
    double? strokeWidth,
    Color? primaryColor,
    Color? secondaryColor,
  }) = _SdLoadingIndicatorMini;

  /// Constructeur usine pour interface claire avec contraste renforcé
  const factory SdLoadingIndicator.light({
    Key? key,
    double? size,
    double? strokeWidth,
    String? message,
    Color? primaryColor,
  }) = _SdLoadingIndicatorLight;

  /// Constructeur usine pour feedback de succès réel
  const factory SdLoadingIndicator.success({
    Key? key,
    double? size,
    String? message,
  }) = _SdLoadingIndicatorSuccess;

  /// Constructeur usine pour feedback d'erreur
  const factory SdLoadingIndicator.error({
    Key? key,
    double? size,
    String? message,
  }) = _SdLoadingIndicatorError;

  @override
  State<SdLoadingIndicator> createState() => _SdLoadingIndicatorState();
}

class _SdLoadingIndicatorState extends State<SdLoadingIndicator>
    with SingleTickerProviderStateMixin {
  late AnimationController _rotationController;

  static const Color defaultSdRed = Color(0xFFFF2E55);
  static const Color defaultSdWhite = Colors.white;

  @override
  void initState() {
    super.initState();
    _rotationController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1100),
    );

    if (widget.mode != SdLoadingMode.success &&
        widget.mode != SdLoadingMode.error) {
      _rotationController.repeat();
    }
  }

  @override
  void didUpdateWidget(covariant SdLoadingIndicator oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.mode != oldWidget.mode) {
      if (widget.mode == SdLoadingMode.success ||
          widget.mode == SdLoadingMode.error) {
        _rotationController.stop();
      } else if (!_rotationController.isAnimating) {
        _rotationController.repeat();
      }
    }
  }

  @override
  void dispose() {
    _rotationController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final effectiveRed = widget.primaryColor ?? defaultSdRed;
    final effectiveWhite = widget.secondaryColor ?? defaultSdWhite;

    switch (widget.mode) {
      case SdLoadingMode.major:
        return _buildMajor(context, effectiveRed, effectiveWhite);
      case SdLoadingMode.mini:
        return _buildMini(context, effectiveRed, effectiveWhite);
      case SdLoadingMode.light:
        return _buildLight(context, effectiveRed);
      case SdLoadingMode.success:
        return _buildSuccess(context);
      case SdLoadingMode.error:
        return _buildError(context);
    }
  }

  Widget _buildMajor(
      BuildContext context, Color primaryColor, Color secondaryColor) {
    final ringSize = widget.size ?? 68.0;
    final stroke = widget.strokeWidth ?? 3.5;

    return Semantics(
      label: widget.message ?? 'Chargement SD CHAT AI en cours',
      child: Column(
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          SizedBox(
            width: ringSize,
            height: ringSize,
            child: Stack(
              alignment: Alignment.center,
              children: [
                AnimatedBuilder(
                  animation: _rotationController,
                  builder: (context, child) {
                    return Transform.rotate(
                      angle: _rotationController.value * 2 * math.pi,
                      child: CustomPaint(
                        size: Size(ringSize, ringSize),
                        painter: _SdRingPainter(
                          color1: primaryColor,
                          color2: secondaryColor,
                          strokeWidth: stroke,
                          trackOpacity: 0.18,
                        ),
                      ),
                    );
                  },
                ),
                widget.centerLogo ?? _buildOfficialSdLogo(ringSize * 0.46),
              ],
            ),
          ),
          if (widget.message != null && widget.message!.isNotEmpty) ...[
            const SizedBox(height: 18),
            Text(
              widget.message!,
              textAlign: TextAlign.center,
              style: GoogleFonts.inter(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                letterSpacing: 0.3,
                color: SDChatColors.textPrimary,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildMini(
      BuildContext context, Color primaryColor, Color secondaryColor) {
    final ringSize = widget.size ?? 22.0;
    final stroke = widget.strokeWidth ?? 2.4;

    return Semantics(
      label: 'Chargement en cours',
      child: SizedBox(
        width: ringSize,
        height: ringSize,
        child: AnimatedBuilder(
          animation: _rotationController,
          builder: (context, child) {
            return Transform.rotate(
              angle: _rotationController.value * 2 * math.pi,
              child: CustomPaint(
                size: Size(ringSize, ringSize),
                painter: _SdRingPainter(
                  color1: primaryColor,
                  color2: secondaryColor,
                  strokeWidth: stroke,
                  trackOpacity: 0.22,
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  Widget _buildLight(BuildContext context, Color primaryColor) {
    final ringSize = widget.size ?? 26.0;
    final stroke = widget.strokeWidth ?? 2.6;
    const secondaryContrastColor = Color(0xFF1E293B);

    return Semantics(
      label: widget.message ?? 'Chargement en cours',
      child: Column(
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          SizedBox(
            width: ringSize,
            height: ringSize,
            child: AnimatedBuilder(
              animation: _rotationController,
              builder: (context, child) {
                return Transform.rotate(
                  angle: _rotationController.value * 2 * math.pi,
                  child: CustomPaint(
                    size: Size(ringSize, ringSize),
                    painter: _SdRingPainter(
                      color1: primaryColor,
                      color2: secondaryContrastColor,
                      strokeWidth: stroke,
                      trackOpacity: 0.14,
                    ),
                  ),
                );
              },
            ),
          ),
          if (widget.message != null && widget.message!.isNotEmpty) ...[
            const SizedBox(height: 10),
            Text(
              widget.message!,
              textAlign: TextAlign.center,
              style: GoogleFonts.inter(
                fontSize: 12,
                fontWeight: FontWeight.w600,
                color: const Color(0xFF0F172A),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildSuccess(BuildContext context) {
    final badgeSize = widget.size ?? 42.0;
    const successGreen = Color(0xFF10B981);

    return Semantics(
      label: widget.message ?? 'Opération réussie',
      child: Column(
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Container(
            width: badgeSize,
            height: badgeSize,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: successGreen.withValues(alpha: 0.15),
              border: Border.all(
                color: successGreen.withValues(alpha: 0.8),
                width: 2.0,
              ),
              boxShadow: [
                BoxShadow(
                  color: successGreen.withValues(alpha: 0.25),
                  blurRadius: 12,
                  spreadRadius: 1,
                ),
              ],
            ),
            child: Icon(
              Icons.check_rounded,
              color: successGreen,
              size: badgeSize * 0.58,
            ),
          ),
          if (widget.message != null && widget.message!.isNotEmpty) ...[
            const SizedBox(height: 14),
            Text(
              widget.message!,
              textAlign: TextAlign.center,
              style: GoogleFonts.inter(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: successGreen,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildError(BuildContext context) {
    final badgeSize = widget.size ?? 42.0;
    const errorRed = Color(0xFFEF4444);

    return Semantics(
      label: widget.message ?? 'Échec de l\'opération',
      child: Column(
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Container(
            width: badgeSize,
            height: badgeSize,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: errorRed.withValues(alpha: 0.15),
              border: Border.all(
                color: errorRed.withValues(alpha: 0.8),
                width: 2.0,
              ),
              boxShadow: [
                BoxShadow(
                  color: errorRed.withValues(alpha: 0.25),
                  blurRadius: 12,
                  spreadRadius: 1,
                ),
              ],
            ),
            child: Icon(
              Icons.close_rounded,
              color: errorRed,
              size: badgeSize * 0.58,
            ),
          ),
          if (widget.message != null && widget.message!.isNotEmpty) ...[
            const SizedBox(height: 14),
            Text(
              widget.message!,
              textAlign: TextAlign.center,
              style: GoogleFonts.inter(
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: errorRed,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildOfficialSdLogo(double dimension) {
    return Container(
      width: dimension,
      height: dimension,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: SDChatColors.surface,
        border: Border.all(
          color: Colors.white.withValues(alpha: 0.15),
          width: 1.0,
        ),
      ),
      alignment: Alignment.center,
      child: Text(
        'SD',
        style: GoogleFonts.inter(
          fontSize: dimension * 0.44,
          fontWeight: FontWeight.w900,
          letterSpacing: 0.8,
          color: Colors.white,
        ),
      ),
    );
  }
}

class _SdRingPainter extends CustomPainter {
  final Color color1;
  final Color color2;
  final double strokeWidth;
  final double trackOpacity;

  _SdRingPainter({
    required this.color1,
    required this.color2,
    required this.strokeWidth,
    required this.trackOpacity,
  });

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height / 2);
    final radius = (size.width - strokeWidth) / 2;

    final trackPaint = Paint()
      ..color = color1.withValues(alpha: trackOpacity)
      ..style = PaintingStyle.stroke
      ..strokeWidth = strokeWidth * 0.7;
    canvas.drawCircle(center, radius, trackPaint);

    final sweepGradient = SweepGradient(
      colors: [
        color1,
        color2,
        color1.withValues(alpha: 0.05),
      ],
      stops: const [0.0, 0.55, 1.0],
    );

    final rect = Rect.fromCircle(center: center, radius: radius);
    final arcPaint = Paint()
      ..shader = sweepGradient.createShader(rect)
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeWidth = strokeWidth;

    canvas.drawArc(rect, 0.0, 1.7 * math.pi, false, arcPaint);
  }

  @override
  bool shouldRepaint(covariant _SdRingPainter oldDelegate) {
    return oldDelegate.color1 != color1 ||
        oldDelegate.color2 != color2 ||
        oldDelegate.strokeWidth != strokeWidth ||
        oldDelegate.trackOpacity != trackOpacity;
  }
}

/// Overlay universel plein écran pour opérations asynchrones
class SdLoadingOverlay extends StatelessWidget {
  final bool isLoading;
  final Widget child;
  final String? message;
  final Widget? centerLogo;
  final bool isDark;

  const SdLoadingOverlay({
    super.key,
    required this.isLoading,
    required this.child,
    this.message,
    this.centerLogo,
    this.isDark = true,
  });

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        child,
        if (isLoading)
          Positioned.fill(
            child: Container(
              color: isDark
                  ? SDChatColors.background.withValues(alpha: 0.85)
                  : Colors.white.withValues(alpha: 0.85),
              child: Center(
                child: SdLoadingIndicator.major(
                  message: message,
                  centerLogo: centerLogo,
                ),
              ),
            ),
          ),
      ],
    );
  }
}

class _SdLoadingIndicatorMajor extends SdLoadingIndicator {
  const _SdLoadingIndicatorMajor({
    super.key,
    super.size,
    super.strokeWidth,
    super.message,
    super.centerLogo,
    super.primaryColor,
    super.secondaryColor,
  }) : super(mode: SdLoadingMode.major);
}

class _SdLoadingIndicatorMini extends SdLoadingIndicator {
  const _SdLoadingIndicatorMini({
    super.key,
    super.size,
    super.strokeWidth,
    super.primaryColor,
    super.secondaryColor,
  }) : super(mode: SdLoadingMode.mini);
}

class _SdLoadingIndicatorLight extends SdLoadingIndicator {
  const _SdLoadingIndicatorLight({
    super.key,
    super.size,
    super.strokeWidth,
    super.message,
    super.primaryColor,
  }) : super(mode: SdLoadingMode.light);
}

class _SdLoadingIndicatorSuccess extends SdLoadingIndicator {
  const _SdLoadingIndicatorSuccess({
    super.key,
    super.size,
    super.message,
  }) : super(mode: SdLoadingMode.success);
}

class _SdLoadingIndicatorError extends SdLoadingIndicator {
  const _SdLoadingIndicatorError({
    super.key,
    super.size,
    super.message,
  }) : super(mode: SdLoadingMode.error);
}
