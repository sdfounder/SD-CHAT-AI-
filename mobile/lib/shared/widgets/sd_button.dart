import 'package:flutter/material.dart';
import '../../core/theme/sd_chat_palette_extension.dart';
import '../../core/theme/sd_chat_tokens.dart';

enum SDButtonVariant { primary, secondary, ghost, danger }

enum SDButtonSize { sm, md, lg }

/// Bouton atomique du Design System SD CHAT AI.
/// Respecte automatiquement le thème actif, l'accent dynamique, les états et l'accessibilité.
class SDButton extends StatelessWidget {
  final String label;
  final VoidCallback? onPressed;
  final SDButtonVariant variant;
  final SDButtonSize size;
  final IconData? icon;
  final bool isLoading;
  final bool fullWidth;
  final String? semanticLabel;

  const SDButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.variant = SDButtonVariant.primary,
    this.size = SDButtonSize.md,
    this.icon,
    this.isLoading = false,
    this.fullWidth = false,
    this.semanticLabel,
  });

  bool get _isEnabled => onPressed != null && !isLoading;

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;

    final double height = switch (size) {
      SDButtonSize.sm => 36,
      SDButtonSize.md => 44,
      SDButtonSize.lg => 52,
    };
    final double fontSize = switch (size) {
      SDButtonSize.sm => 13,
      SDButtonSize.md => 14,
      SDButtonSize.lg => 15,
    };
    final double hPad = switch (size) {
      SDButtonSize.sm => SDSpacing.md,
      SDButtonSize.md => SDSpacing.lg,
      SDButtonSize.lg => SDSpacing.xl,
    };

    final (Color bg, Color fg, Color? borderColor) = switch (variant) {
      SDButtonVariant.primary => (colors.accent, colors.onAccent, null),
      SDButtonVariant.secondary => (colors.surfaceSecondary, colors.textPrimary, colors.borderMedium),
      SDButtonVariant.ghost => (Colors.transparent, colors.textSecondary, null),
      SDButtonVariant.danger => (colors.error, Colors.white, null),
    };

    final effectiveBg = _isEnabled ? bg : bg.withValues(alpha: 0.45);
    final effectiveFg = _isEnabled ? fg : fg.withValues(alpha: 0.6);

    final Widget content = Row(
      mainAxisSize: fullWidth ? MainAxisSize.max : MainAxisSize.min,
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        if (isLoading) ...[
          SizedBox(
            width: 16,
            height: 16,
            child: CircularProgressIndicator(
              strokeWidth: 2,
              valueColor: AlwaysStoppedAnimation<Color>(effectiveFg),
            ),
          ),
          const SizedBox(width: SDSpacing.sm),
        ] else if (icon != null) ...[
          Icon(icon, size: fontSize + 3, color: effectiveFg),
          const SizedBox(width: SDSpacing.sm),
        ],
        Flexible(
          child: Text(
            label,
            overflow: TextOverflow.ellipsis,
            maxLines: 1,
            style: TextStyle(
              color: effectiveFg,
              fontSize: fontSize,
              fontWeight: FontWeight.w600,
              letterSpacing: -0.1,
            ),
          ),
        ),
      ],
    );

    return Semantics(
      button: true,
      enabled: _isEnabled,
      excludeSemantics: semanticLabel != null,
      label: semanticLabel ?? label,
      child: AnimatedContainer(
        duration: reduceMotion ? Duration.zero : SDMotion.fast,
        curve: SDMotion.curve,
        constraints: BoxConstraints(minHeight: height),
        width: fullWidth ? double.infinity : null,
        decoration: BoxDecoration(
          color: effectiveBg,
          borderRadius: BorderRadius.circular(SDRadius.md),
          border: borderColor != null ? Border.all(color: borderColor, width: 1) : null,
        ),
        child: Material(
          color: Colors.transparent,
          borderRadius: BorderRadius.circular(SDRadius.md),
          child: InkWell(
            onTap: _isEnabled ? onPressed : null,
            borderRadius: BorderRadius.circular(SDRadius.md),
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: hPad, vertical: SDSpacing.sm),
              child: content,
            ),
          ),
        ),
      ),
    );
  }
}
