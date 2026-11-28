import 'package:flutter/material.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/auth_service.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_avatar.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_chat_logo_widget.dart';
import '../services/profile_service.dart';
import '../widgets/accent_color_picker_sheet.dart';
import '../widgets/appearance_selector_sheet.dart';
import '../widgets/font_size_slider_sheet.dart';
import '../widgets/language_selector_sheet.dart';
import '../widgets/logout_confirm_dialog.dart';
import '../widgets/version_check_dialog.dart';
import 'account_settings_screen.dart';
import 'data_control_screen.dart';
import 'help_feedback_screen.dart';
import 'terms_of_service_screen.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final _auth = AuthService();
  final _settings = SettingsService.instance;
  final _profileService = ProfileService.instance;

  String? _avatarUrl;
  String? _fullName;
  String? _email;
  String? _plan;

  @override
  void initState() {
    super.initState();
    _loadUserHeader();
  }

  Future<void> _loadUserHeader() async {
    final profile = await _profileService.fetchProfile();
    if (mounted) {
      setState(() {
        if (profile != null) {
          _fullName = profile['full_name'] as String? ?? _auth.currentUserName;
          _avatarUrl = profile['avatar_url'] as String? ?? _auth.currentAvatarUrl;
          _email = profile['email'] as String? ?? _auth.currentUserEmail;
          final rawTier =
              (profile['tier'] as String?) ?? (profile['subscription_plan'] as String?);
          _plan = (rawTier != null && rawTier.trim().isNotEmpty)
              ? rawTier.toLowerCase()
              : 'free';
        } else {
          _fullName = _auth.currentUserName;
          _avatarUrl = _auth.currentAvatarUrl;
          _email = _auth.currentUserEmail;
          _plan = 'free';
        }
      });
    }
  }

  String _getThemeLabel(ThemeMode mode, String lang) {
    switch (mode) {
      case ThemeMode.light:
        return SettingsStrings.t('theme_light', lang);
      case ThemeMode.system:
        return SettingsStrings.t('theme_system', lang);
      case ThemeMode.dark:
        return SettingsStrings.t('theme_dark', lang);
    }
  }

  String _getFontLabel(double scale, String lang) {
    if (scale <= 0.90) return SettingsStrings.t('font_small', lang);
    if (scale <= 1.05) return SettingsStrings.t('font_normal', lang);
    if (scale <= 1.20) return SettingsStrings.t('font_large', lang);
    return SettingsStrings.t('font_huge', lang);
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _settings,
      builder: (context, _) {
        final colors = context.sdColors;
        final lang = _settings.languageCode;
        final accent = colors.accent;

        return Scaffold(
          backgroundColor: colors.background,
          appBar: AppBar(
            backgroundColor: colors.surface,
            elevation: 0,
            title: Text(
              SettingsStrings.t('settings_hub_title', lang),
              style: TextStyle(
                fontSize: 19,
                fontWeight: FontWeight.w700,
                color: colors.textPrimary,
              ),
            ),
            centerTitle: false,
          ),
          body: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: SDBreakpoints.contentMaxWidth),
              child: ListView(
                padding: const EdgeInsets.symmetric(
                  horizontal: SDSpacing.lg,
                  vertical: SDSpacing.md,
                ),
                children: [
                  // En-tête profil cliquable
                  SDCard(
                    padding: const EdgeInsets.all(SDSpacing.lg),
                    borderRadius: SDRadius.lg,
                    semanticLabel:
                        '${_fullName ?? 'Utilisateur SD'}, gérer le profil et les identifiants',
                    onTap: () async {
                      await Navigator.push(
                        context,
                        MaterialPageRoute(builder: (_) => const AccountSettingsScreen()),
                      );
                      _loadUserHeader();
                    },
                    child: Row(
                      children: [
                        Stack(
                          children: [
                            SDAvatar(
                              avatarUrl: _avatarUrl,
                              radius: 28,
                              iconSize: 28,
                            ),
                            Positioned(
                              bottom: 0,
                              right: 0,
                              child: Container(
                                padding: const EdgeInsets.all(3),
                                decoration: BoxDecoration(
                                  color: accent,
                                  shape: BoxShape.circle,
                                ),
                                child: Icon(
                                  Icons.edit,
                                  size: 10,
                                  color: colors.onAccent,
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(width: SDSpacing.md + 2),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Flexible(
                                    child: Text(
                                      _fullName ?? 'Utilisateur SD',
                                      style: TextStyle(
                                        fontSize: 16,
                                        fontWeight: FontWeight.w700,
                                        color: colors.textPrimary,
                                      ),
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                  const SizedBox(width: SDSpacing.sm),
                                  Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 6,
                                      vertical: 2,
                                    ),
                                    decoration: BoxDecoration(
                                      color: colors.accentDim,
                                      borderRadius: BorderRadius.circular(6),
                                    ),
                                    child: Text(
                                      _plan == 'premium' ? 'PREMIUM' : 'FREE',
                                      style: TextStyle(
                                        color: accent,
                                        fontSize: 10,
                                        fontWeight: FontWeight.w800,
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 3),
                              Text(
                                _email ?? '',
                                style: TextStyle(
                                  fontSize: 13,
                                  color: colors.textSecondary,
                                ),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                              const SizedBox(height: 4),
                              Text(
                                'Gérer le profil et les identifiants →',
                                style: TextStyle(
                                  fontSize: 11.5,
                                  color: accent,
                                  fontWeight: FontWeight.w500,
                                ),
                              ),
                            ],
                          ),
                        ),
                        Icon(
                          Icons.arrow_forward_ios_rounded,
                          size: 14,
                          color: colors.textMuted,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: SDSpacing.xl),

                  // SECTION : COMPTE & DONNÉES
                  _buildSectionTitle(
                    colors,
                    SettingsStrings.t('section_account_data', lang),
                  ),
                  const SizedBox(height: SDSpacing.sm),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.person_outline_rounded,
                    title: SettingsStrings.t('account_title', lang),
                    subtitle: SettingsStrings.t('account_subtitle', lang),
                    accentColor: accent,
                    onTap: () async {
                      await Navigator.push(
                        context,
                        MaterialPageRoute(builder: (_) => const AccountSettingsScreen()),
                      );
                      _loadUserHeader();
                    },
                  ),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.shield_outlined,
                    title: SettingsStrings.t('data_title', lang),
                    subtitle: SettingsStrings.t('data_subtitle', lang),
                    accentColor: accent,
                    onTap: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(builder: (_) => const DataControlScreen()),
                      );
                    },
                  ),
                  const SizedBox(height: SDSpacing.lg + 2),

                  // SECTION : EXPÉRIENCE & PRÉFÉRENCES
                  _buildSectionTitle(
                    colors,
                    SettingsStrings.t('section_preferences', lang),
                  ),
                  const SizedBox(height: SDSpacing.sm),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.language_rounded,
                    title: SettingsStrings.t('language_title', lang),
                    subtitle: lang == 'fr'
                        ? SettingsStrings.t('lang_french', lang)
                        : SettingsStrings.t('lang_english', lang),
                    accentColor: accent,
                    onTap: () {
                      showModalBottomSheet(
                        context: context,
                        isScrollControlled: true,
                        backgroundColor: Colors.transparent,
                        builder: (_) => const LanguageSelectorSheet(),
                      );
                    },
                  ),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.palette_outlined,
                    title: SettingsStrings.t('appearance_title', lang),
                    subtitle: _getThemeLabel(_settings.themeMode, lang),
                    accentColor: accent,
                    onTap: () {
                      showModalBottomSheet(
                        context: context,
                        isScrollControlled: true,
                        backgroundColor: Colors.transparent,
                        builder: (_) => const AppearanceSelectorSheet(),
                      );
                    },
                  ),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.format_size_rounded,
                    title: SettingsStrings.t('font_size_title', lang),
                    subtitle: _getFontLabel(_settings.fontScale, lang),
                    accentColor: accent,
                    onTap: () {
                      showModalBottomSheet(
                        context: context,
                        isScrollControlled: true,
                        backgroundColor: Colors.transparent,
                        builder: (_) => const FontSizeSliderSheet(),
                      );
                    },
                  ),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.color_lens_outlined,
                    title: SettingsStrings.t('customization_title', lang),
                    subtitle: _settings.accentColorKey == 'yellow'
                        ? 'Aura Amber (Jaune)'
                        : _settings.accentColorKey,
                    accentColor: accent,
                    trailing: Container(
                      width: 20,
                      height: 20,
                      decoration: BoxDecoration(
                        color: _settings.accentColor,
                        shape: BoxShape.circle,
                        border: Border.all(color: colors.borderMedium, width: 1.5),
                      ),
                    ),
                    onTap: () {
                      showModalBottomSheet(
                        context: context,
                        isScrollControlled: true,
                        backgroundColor: Colors.transparent,
                        builder: (_) => const AccentColorPickerSheet(),
                      );
                    },
                  ),
                  const SizedBox(height: SDSpacing.lg + 2),

                  // SECTION : SYSTÈME & SUPPORT
                  _buildSectionTitle(
                    colors,
                    SettingsStrings.t('section_about_support', lang),
                  ),
                  const SizedBox(height: SDSpacing.sm),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.system_update_rounded,
                    title: SettingsStrings.t('updates_title', lang),
                    subtitle: SettingsStrings.t('updates_subtitle', lang),
                    accentColor: accent,
                    onTap: () {
                      showDialog(
                        context: context,
                        builder: (_) => const VersionCheckDialog(),
                      );
                    },
                  ),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.description_outlined,
                    title: SettingsStrings.t('terms_title', lang),
                    subtitle: SettingsStrings.t('terms_subtitle', lang),
                    accentColor: accent,
                    onTap: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(builder: (_) => const TermsOfServiceScreen()),
                      );
                    },
                  ),
                  _buildSettingTile(
                    colors: colors,
                    icon: Icons.help_outline_rounded,
                    title: SettingsStrings.t('help_title', lang),
                    subtitle: SettingsStrings.t('help_subtitle', lang),
                    accentColor: accent,
                    onTap: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(builder: (_) => const HelpFeedbackScreen()),
                      );
                    },
                  ),
                  const SizedBox(height: SDSpacing.xl + 2),

                  // BOUTON DÉCONNEXION
                  Semantics(
                    button: true,
                    label: SettingsStrings.t('logout_title', lang),
                    child: Container(
                      margin: const EdgeInsets.symmetric(vertical: 6),
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(SDRadius.md),
                        border: Border.all(
                          color: colors.error.withValues(alpha: 0.35),
                          width: 0.8,
                        ),
                      ),
                      child: Material(
                        color: Colors.transparent,
                        child: ListTile(
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: SDSpacing.lg,
                            vertical: SDSpacing.xs,
                          ),
                          tileColor: colors.error.withValues(alpha: 0.08),
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(SDRadius.md),
                          ),
                          leading: Container(
                            padding: const EdgeInsets.all(SDSpacing.sm),
                            decoration: BoxDecoration(
                              color: colors.error.withValues(alpha: 0.14),
                              borderRadius: BorderRadius.circular(SDRadius.sm),
                            ),
                            child: Icon(Icons.logout_rounded, color: colors.error, size: 20),
                          ),
                          title: Text(
                            SettingsStrings.t('logout_title', lang),
                            style: TextStyle(
                              color: colors.error,
                              fontSize: 15,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          subtitle: Text(
                            SettingsStrings.t('logout_subtitle', lang),
                            style: TextStyle(
                              color: colors.error.withValues(alpha: 0.85),
                              fontSize: 12,
                            ),
                          ),
                          trailing: Icon(
                            Icons.arrow_forward_ios_rounded,
                            size: 14,
                            color: colors.error,
                          ),
                          onTap: () {
                            showDialog(
                              context: context,
                              builder: (_) => const LogoutConfirmDialog(),
                            );
                          },
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: SDSpacing.xxl),

                  // Mention officielle du créateur et de l'écosystème
                  Center(
                    child: Column(
                      children: [
                        const SDChatLogo(size: 34, withGlow: true),
                        const SizedBox(height: SDSpacing.md),
                        Text(
                          'SD — Build the Future with AI',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                            color: accent,
                            letterSpacing: 0.4,
                          ),
                        ),
                        const SizedBox(height: SDSpacing.xs),
                        Text(
                          'Conçu et développé par Sekou Diaby • v1.0.0 (Release)',
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            fontSize: 11,
                            color: colors.textMuted,
                          ),
                        ),
                        const SizedBox(height: SDSpacing.xl),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _buildSectionTitle(SDChatPaletteExtension colors, String title) {
    return Padding(
      padding: const EdgeInsets.only(left: 4, bottom: 2),
      child: Text(
        title.toUpperCase(),
        style: TextStyle(
          fontSize: 11.5,
          fontWeight: FontWeight.w700,
          color: colors.textMuted,
          letterSpacing: 0.6,
        ),
      ),
    );
  }

  Widget _buildSettingTile({
    required SDChatPaletteExtension colors,
    required IconData icon,
    required String title,
    required String subtitle,
    required Color accentColor,
    Widget? trailing,
    required VoidCallback onTap,
  }) {
    return Container(
      margin: const EdgeInsets.only(bottom: SDSpacing.sm),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(SDRadius.md),
        border: Border.all(color: colors.border, width: 0.8),
      ),
      child: Material(
        color: Colors.transparent,
        child: ListTile(
          contentPadding: const EdgeInsets.symmetric(
            horizontal: SDSpacing.md + 2,
            vertical: 2,
          ),
          leading: Container(
            padding: const EdgeInsets.all(SDSpacing.sm),
            decoration: BoxDecoration(
              color: accentColor.withValues(alpha: 0.12),
              borderRadius: BorderRadius.circular(SDRadius.sm),
            ),
            child: Icon(icon, color: accentColor, size: 20),
          ),
          title: Text(
            title,
            style: TextStyle(
              fontSize: 14.5,
              fontWeight: FontWeight.w600,
              color: colors.textPrimary,
            ),
          ),
          subtitle: Text(
            subtitle,
            style: TextStyle(
              fontSize: 12,
              color: colors.textSecondary,
            ),
          ),
          trailing: trailing ??
              Icon(
                Icons.arrow_forward_ios_rounded,
                size: 13,
                color: colors.textMuted,
              ),
          onTap: onTap,
        ),
      ),
    );
  }
}
