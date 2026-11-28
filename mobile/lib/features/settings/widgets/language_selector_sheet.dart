import 'package:flutter/material.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_sheet_header.dart';

class LanguageSelectorSheet extends StatelessWidget {
  const LanguageSelectorSheet({super.key});

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final settings = SettingsService.instance;
    final currentLang = settings.languageCode;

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
                title: SettingsStrings.t('language_title', currentLang),
                subtitle: SettingsStrings.t('language_subtitle', currentLang),
                icon: Icons.language_rounded,
              ),
              const SizedBox(height: SDSpacing.lg),
              _buildLanguageOption(
                context: context,
                colors: colors,
                flag: '🇫🇷',
                title: SettingsStrings.t('lang_french', currentLang),
                isSelected: currentLang == 'fr',
                onTap: () {
                  settings.setLanguage('fr');
                  Navigator.pop(context);
                },
              ),
              const SizedBox(height: SDSpacing.sm + 2),
              _buildLanguageOption(
                context: context,
                colors: colors,
                flag: '🇬🇧',
                title: SettingsStrings.t('lang_english', currentLang),
                isSelected: currentLang == 'en',
                onTap: () {
                  settings.setLanguage('en');
                  Navigator.pop(context);
                },
              ),
              const SizedBox(height: SDSpacing.lg),
              SDCard(
                variant: SDCardVariant.elevated,
                padding: const EdgeInsets.all(SDSpacing.md),
                borderRadius: SDRadius.md,
                child: Row(
                  children: [
                    Icon(Icons.auto_awesome_rounded, color: colors.accent, size: 18),
                    const SizedBox(width: SDSpacing.sm + 2),
                    Expanded(
                      child: Text(
                        'Bientôt disponibles : N\'Ko (ߒߞߏ), ADLaM (𞤀𞤣𞤤𞤢𞤥) et Susu (Sosoxui)',
                        style: TextStyle(
                          fontSize: 12,
                          color: colors.textMuted,
                          fontWeight: FontWeight.w500,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildLanguageOption({
    required BuildContext context,
    required SDChatPaletteExtension colors,
    required String flag,
    required String title,
    required bool isSelected,
    required VoidCallback onTap,
  }) {
    final reduceMotion = context.sdReduceMotion;

    return Semantics(
      button: true,
      selected: isSelected,
      label: title,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(SDRadius.md),
        child: AnimatedContainer(
          duration: reduceMotion ? Duration.zero : SDMotion.fast,
          curve: SDMotion.curve,
          constraints: const BoxConstraints(minHeight: 52),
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
              Text(flag, style: const TextStyle(fontSize: 22)),
              const SizedBox(width: SDSpacing.md + 2),
              Expanded(
                child: Text(
                  title,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: isSelected ? FontWeight.w600 : FontWeight.w500,
                    color: isSelected ? colors.textPrimary : colors.textSecondary,
                  ),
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
