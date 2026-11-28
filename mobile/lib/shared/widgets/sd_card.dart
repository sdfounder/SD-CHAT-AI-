import 'package:flutter/material.dart';
import '../../core/theme/sd_chat_palette_extension.dart';
import '../../core/theme/sd_chat_tokens.dart';

enum SDCardVariant { standard, elevated, outlined, accent }

/// Carte atomique du Design System SD CHAT AI.
class SDCard extends StatelessWidget {
  final Widget child;
  final SDCardVariant variant;
  final VoidCallback? onTap;
  final EdgeInsetsGeometry? padding;
  final double borderRadius;
  final String? semanticLabel;

  const SDCard({
    super.key,
    required this.child,
    this.variant = SDCardVariant.standard,
    this.onTap,
    this.padding,
    this.borderRadius = SDRadius.lg,
    this.semanticLabel,
  });

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;

    final (Color bg, Color borderColor) = switch (variant) {
      SDCardVariant.standard => (colors.surface, colors.border),
      SDCardVariant.elevated => (colors.surfaceSecondary, colors.borderMedium),
      SDCardVariant.outlined => (Colors.transparent, colors.borderMedium),
      SDCardVariant.accent => (colors.accentDim, colors.accent.withValues(alpha: 0.45)),
    };

    final radius = BorderRadius.circular(borderRadius);
    final inner = Padding(
      padding: padding ?? const EdgeInsets.all(SDSpacing.lg),
      child: child,
    );

    final card = Container(
      decoration: BoxDecoration(
        color: bg,
        borderRadius: radius,
        border: Border.all(color: borderColor, width: 1),
      ),
      child: onTap != null
          ? Material(
              color: Colors.transparent,
              borderRadius: radius,
              child: InkWell(
                onTap: onTap,
                borderRadius: radius,
                child: inner,
              ),
            )
          : inner,
    );

    if (semanticLabel == null) return card;
    return Semantics(
      container: true,
      button: onTap != null,
      label: semanticLabel,
      child: card,
    );
  }
}
