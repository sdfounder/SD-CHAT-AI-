import 'package:flutter/material.dart';
import '../../core/theme/sd_chat_palette_extension.dart';
import '../../core/theme/sd_chat_tokens.dart';

/// En-tête standardisé pour les BottomSheets et panneaux modaux SD CHAT AI.
class SDSheetHeader extends StatelessWidget {
  final String title;
  final String? subtitle;
  final IconData? icon;
  final VoidCallback? onClose;

  const SDSheetHeader({
    super.key,
    required this.title,
    this.subtitle,
    this.icon,
    this.onClose,
  });

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const SizedBox(height: SDSpacing.sm),
        Container(
          width: 36,
          height: 4,
          decoration: BoxDecoration(
            color: colors.borderMedium,
            borderRadius: BorderRadius.circular(SDRadius.pill),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(
            SDSpacing.lg,
            SDSpacing.md,
            SDSpacing.sm,
            SDSpacing.md,
          ),
          child: Row(
            children: [
              if (icon != null) ...[
                Container(
                  width: 36,
                  height: 36,
                  decoration: BoxDecoration(
                    color: colors.accentDim,
                    borderRadius: BorderRadius.circular(SDRadius.sm),
                  ),
                  child: Icon(icon, size: 19, color: colors.accent),
                ),
                const SizedBox(width: SDSpacing.md),
              ],
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Semantics(
                      header: true,
                      child: Text(
                        title,
                        style: TextStyle(
                          color: colors.textPrimary,
                          fontSize: 16,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    if (subtitle != null) ...[
                      const SizedBox(height: 2),
                      Text(
                        subtitle!,
                        style: TextStyle(
                          color: colors.textSecondary,
                          fontSize: 13,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              if (onClose != null)
                Semantics(
                  button: true,
                  label: 'Fermer',
                  child: IconButton(
                    tooltip: 'Fermer',
                    onPressed: onClose,
                    icon: Icon(Icons.close_rounded, color: colors.textSecondary, size: 20),
                  ),
                ),
            ],
          ),
        ),
        Divider(color: colors.border, height: 1),
      ],
    );
  }
}
