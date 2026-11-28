import 'package:flutter/material.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/auth_service.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_button.dart';

class LogoutConfirmDialog extends StatelessWidget {
  const LogoutConfirmDialog({super.key});

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;

    return AlertDialog(
      backgroundColor: colors.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(SDRadius.lg + 2),
        side: BorderSide(color: colors.borderMedium, width: 0.8),
      ),
      title: Row(
        children: [
          Container(
            padding: const EdgeInsets.all(SDSpacing.sm),
            decoration: BoxDecoration(
              color: colors.error.withValues(alpha: 0.14),
              borderRadius: BorderRadius.circular(SDRadius.sm + 2),
            ),
            child: Icon(Icons.logout_rounded, color: colors.error, size: 22),
          ),
          const SizedBox(width: SDSpacing.md),
          Expanded(
            child: Text(
              SettingsStrings.t('logout_title', lang),
              style: TextStyle(
                fontSize: 17,
                fontWeight: FontWeight.w700,
                color: colors.textPrimary,
              ),
            ),
          ),
        ],
      ),
      content: Text(
        SettingsStrings.t('logout_confirm_msg', lang),
        style: TextStyle(
          fontSize: 14,
          color: colors.textSecondary,
          height: 1.4,
        ),
      ),
      actions: [
        SDButton(
          label: SettingsStrings.t('cancel', lang),
          variant: SDButtonVariant.ghost,
          size: SDButtonSize.sm,
          onPressed: () => Navigator.pop(context),
        ),
        SDButton(
          label: SettingsStrings.t('logout_title', lang),
          variant: SDButtonVariant.danger,
          size: SDButtonSize.sm,
          onPressed: () async {
            Navigator.pop(context);
            Navigator.of(context).popUntil((route) => route.isFirst);
            await AuthService().signOut();
          },
        ),
      ],
    );
  }
}
