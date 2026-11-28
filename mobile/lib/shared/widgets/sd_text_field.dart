import 'package:flutter/material.dart';
import '../../core/theme/sd_chat_palette_extension.dart';
import '../../core/theme/sd_chat_tokens.dart';

/// Champ texte atomique du Design System SD CHAT AI.
class SDTextField extends StatelessWidget {
  final TextEditingController? controller;
  final String? label;
  final String? hintText;
  final String? errorText;
  final IconData? prefixIcon;
  final Widget? suffixIcon;
  final bool obscureText;
  final int maxLines;
  final int minLines;
  final bool enabled;
  final TextInputType? keyboardType;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;
  final String? semanticLabel;

  const SDTextField({
    super.key,
    this.controller,
    this.label,
    this.hintText,
    this.errorText,
    this.prefixIcon,
    this.suffixIcon,
    this.obscureText = false,
    this.maxLines = 1,
    this.minLines = 1,
    this.enabled = true,
    this.keyboardType,
    this.onChanged,
    this.onSubmitted,
    this.semanticLabel,
  });

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final radius = BorderRadius.circular(SDRadius.md);

    return Semantics(
      textField: true,
      enabled: enabled,
      label: semanticLabel ?? label ?? hintText,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (label != null) ...[
            Text(
              label!,
              style: TextStyle(
                color: colors.textSecondary,
                fontSize: 13,
                fontWeight: FontWeight.w500,
              ),
            ),
            const SizedBox(height: SDSpacing.xs + 2),
          ],
          TextField(
            controller: controller,
            obscureText: obscureText,
            maxLines: obscureText ? 1 : maxLines,
            minLines: minLines,
            enabled: enabled,
            keyboardType: keyboardType,
            onChanged: onChanged,
            onSubmitted: onSubmitted,
            style: TextStyle(color: colors.textPrimary, fontSize: 14),
            cursorColor: colors.accent,
            decoration: InputDecoration(
              hintText: hintText,
              hintStyle: TextStyle(color: colors.textMuted, fontSize: 14),
              errorText: errorText,
              errorStyle: TextStyle(color: colors.error, fontSize: 12),
              filled: true,
              fillColor: enabled ? colors.surface : colors.surfaceSecondary.withValues(alpha: 0.5),
              prefixIcon: prefixIcon != null ? Icon(prefixIcon, size: 19, color: colors.textSecondary) : null,
              suffixIcon: suffixIcon,
              contentPadding: const EdgeInsets.symmetric(
                horizontal: SDSpacing.md + 2,
                vertical: SDSpacing.md,
              ),
              border: OutlineInputBorder(
                borderRadius: radius,
                borderSide: BorderSide(color: colors.borderMedium),
              ),
              enabledBorder: OutlineInputBorder(
                borderRadius: radius,
                borderSide: BorderSide(color: colors.borderMedium),
              ),
              focusedBorder: OutlineInputBorder(
                borderRadius: radius,
                borderSide: BorderSide(color: colors.accent, width: 1.5),
              ),
              errorBorder: OutlineInputBorder(
                borderRadius: radius,
                borderSide: BorderSide(color: colors.error, width: 1.2),
              ),
              focusedErrorBorder: OutlineInputBorder(
                borderRadius: radius,
                borderSide: BorderSide(color: colors.error, width: 1.5),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
