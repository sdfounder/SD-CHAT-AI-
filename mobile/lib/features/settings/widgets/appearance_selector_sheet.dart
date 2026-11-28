import 'package:flutter/material.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_sheet_header.dart';

class AppearanceSelectorSheet extends StatelessWidget {
  const AppearanceSelectorSheet({super.key});

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final settings = SettingsService.instance;
    final currentLang = settings.languageCode;
    final currentTheme = settings.themeMode;

    return Container(
      padding: const EdgeInsets.fromLTRB(
        SDSpacing.xl,
        SDSpacing.md,
        SDSpacing.xl,
        SDSpacing.xl,
      ),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: const BorderRadius.vertical(top: Radius.circular(SDRadius.xl)),
      ),
      child: SafeArea(
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SDSheetHeader(
                title: SettingsStrings.t('appearance_title', currentLang),
                subtitle: SettingsStrings.t('appearance_subtitle', currentLang),
                icon: Icons.palette_outlined,
              ),
              const SizedBox(height: SDSpacing.lg),
              _buildOption(
                context: context,
                colors: colors,
                icon: Icons.dark_mode_rounded,
                title: SettingsStrings.t('theme_dark', currentLang),
                subtitle: 'Aura Obsidian — Confort visuel optimal',
                isSelected: currentTheme == ThemeMode.dark,
                onTap: () {
                  settings.setThemeMode(ThemeMode.dark);
                  Navigator.pop(context);
                },
              ),
              const SizedBox(height: SDSpacing.sm + 2),
              _buildOption(
                context: context,
                colors: colors,
                icon: Icons.light_mode_rounded,
                title: SettingsStrings.t('theme_light', currentLang),
                subtitle: 'Alabaster & Warm Amber — Luminosité nette et sobre',
                isSelected: currentTheme == ThemeMode.light,
                onTap: () {
                  settings.setThemeMode(ThemeMode.light);
                  Navigator.pop(context);
                },
              ),
              const SizedBox(height: SDSpacing.sm + 2),
              _buildOption(
                context: context,
                colors: colors,
                icon: Icons.brightness_auto_rounded,
                title: SettingsStrings.t('theme_system', currentLang),
                subtitle: 'Suit automatiquement les réglages de votre appareil',
                isSelected: currentTheme == ThemeMode.system,
                onTap: () {
                  settings.setThemeMode(ThemeMode.system);
                  Navigator.pop(context);
                },
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildOption({
    required BuildContext context,
    required SDChatPaletteExtension colors,
    required IconData icon,
    required String title,
    required String subtitle,
    required bool isSelected,
    required VoidCallback onTap,
  }) {
    final reduceMotion = context.sdReduceMotion;

    return Semantics(
      button: true,
      selected: isSelected,
      label: '$title — $subtitle',
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(SDRadius.md),
        child: AnimatedContainer(
          duration: reduceMotion ? Duration.zero : SDMotion.fast,
          curve: SDMotion.curve,
          constraints: const BoxConstraints(minHeight: 56),
          padding: const EdgeInsets.symmetric(
            horizontal: SDSpacing.lg,
            vertical: SDSpacing.md + 2,
          ),
          decoration: BoxDecoration(
            color: isSelected ? colors.surfaceHighlight : colors.surfaceSecondary,
            borderRadius: BorderRadius.circular(SDRadius.md),
            border: Border.all(
              color: isSelected ? colors.accent : colors.border,
              width: isSelected ? 1.4 : 0.8,
            ),
          ),
          child: Row(
            children: [
              Container(
                padding: const EdgeInsets.all(SDSpacing.sm),
                decoration: BoxDecoration(
                  color: isSelected ? colors.accentDim : colors.surface,
                  borderRadius: BorderRadius.circular(SDRadius.sm),
                ),
                child: Icon(
                  icon,
                  color: isSelected ? colors.accent : colors.textSecondary,
                  size: 20,
                ),
              ),
              const SizedBox(width: SDSpacing.md + 2),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: isSelected ? FontWeight.w600 : FontWeight.w500,
                        color: isSelected ? colors.textPrimary : colors.textSecondary,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      subtitle,
                      style: TextStyle(fontSize: 12, color: colors.textMuted),
                    ),
                  ],
                ),
              ),
              if (isSelected)
                Icon(Icons.check_circle_rounded, color: colors.accent, size: 20),
            ],
          ),
        ),
      ),
    );
  }
}
